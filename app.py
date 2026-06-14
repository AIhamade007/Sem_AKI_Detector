import os
import sqlite3
from datetime import datetime, timedelta
from flask import Flask, jsonify, render_template, request
import pandas as pd

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def median(vals):
    svals = sorted(vals)
    mid = len(svals) // 2
    if len(svals) % 2 == 0:
        return (svals[mid - 1] + svals[mid]) / 2
    return svals[mid]


def resolve_anomaly(readings):
    dialysis = any(r.get('dialysis') for r in readings)
    esrd = any(r.get('esrd') for r in readings)
    if dialysis:
        return 'Dialysis Protocol'
    if esrd:
        return 'ESRD Baseline'
    return None


def query_clinical_events(subject_id=None):
    conn = sqlite3.connect(db_path)
    try:
        query = """
            SELECT subject_id, icustay_id, charttime, valuenum,
                   has_esrd, had_dialysis, COALESCE(had_surgery, 0)
            FROM clinical_events
            WHERE valuenum IS NOT NULL
        """
        params = []
        if subject_id is not None:
            query += " AND subject_id = ?"
            params.append(subject_id)
        query += " ORDER BY subject_id, icustay_id, charttime"
        cursor = conn.execute(query, params)
        rows = cursor.fetchall()
    finally:
        conn.close()

    groups = {}
    for sid, icu, charttime, valuenum, has_esrd, had_dialysis, had_surgery in rows:
        key = (sid, icu)
        if key not in groups:
            groups[key] = []
        groups[key].append({
            't': charttime,
            'v': valuenum,
            'icu': icu,
            'esrd': bool(has_esrd),
            'dialysis': bool(had_dialysis),
            'surgery': bool(had_surgery),
        })

    result = []
    for (sid, icu), readings in groups.items():
        if not readings:
            continue

        timestamps = []
        for r in readings:
            dt = datetime.fromisoformat(r['t'].replace(' ', 'T'))
            timestamps.append(dt)

        ms_per_48h = timedelta(hours=48)
        max_delta = 0.0
        point_risks = []

        for i, r in enumerate(readings):
            cur_val = r['v']
            cur_time = timestamps[i]
            window_min = cur_val
            for j in range(i, -1, -1):
                if cur_time - timestamps[j] > ms_per_48h:
                    break
                if readings[j]['v'] < window_min:
                    window_min = readings[j]['v']
            d = cur_val - window_min
            if d > max_delta:
                max_delta = d
            point_risks.append('High' if d >= 0.3 else 'Medium' if d >= 0.15 else 'Low')

        risk = 'High' if max_delta >= 0.3 else 'Medium' if max_delta >= 0.15 else 'Low'

        anomaly = resolve_anomaly(readings)

        clean_readings = [{'t': r['t'], 'v': r['v'], 'icu': r['icu']} for r in readings]

        result.append({
            'i': int(sid),
            'n': f'Subject {sid}',
            'f': False,
            'c': len(readings),
            't': clean_readings,
            'risk': risk,
            'delta': round(max_delta, 2),
            'pointRisks': point_risks,
            'anomaly': anomaly,
            'icu': int(icu) if icu is not None else None,
            'esrd': any(r.get('esrd') for r in readings),
            'dialysis': any(r.get('dialysis') for r in readings),
            'surgery': any(r.get('surgery') for r in readings),
            'first_charttime': readings[0]['t'],
            'last_charttime': readings[-1]['t'],
        })

    return result


def process_patient(entry):
    raw_timeline = entry['t']
    raw_risks = entry.get('pointRisks', [])

    indices = sorted(range(len(raw_timeline)), key=lambda i: raw_timeline[i]['t'])
    sorted_timeline = [raw_timeline[i] for i in indices]
    sorted_risks = [raw_risks[i] for i in indices] if raw_risks else []

    minute_map = {}
    minute_risk = {}
    for i, pt in enumerate(sorted_timeline):
        min_key = pt['t'][:16]
        if min_key not in minute_map:
            minute_map[min_key] = []
        minute_map[min_key].append(pt['v'])
        minute_risk[min_key] = sorted_risks[i] if i < len(sorted_risks) else 'Low'

    minute_keys = sorted(minute_map.keys())

    timeline = []
    for mk in minute_keys:
        vals = minute_map[mk]
        m = median(vals)
        timeline.append({
            'date': mk.replace(' ', 'T') + ':00',
            'creatinine': round(m, 2)
        })

    full_point_risks = [minute_risk[mk] for mk in minute_keys]

    MAX_CHART_POINTS = 20
    if len(timeline) > MAX_CHART_POINTS:
        chart_timeline = []
        chart_risks = []
        step = (len(timeline) - 1) / (MAX_CHART_POINTS - 1)
        for i in range(MAX_CHART_POINTS):
            idx = round(i * step)
            chart_timeline.append(timeline[idx])
            chart_risks.append(full_point_risks[idx])
    else:
        chart_timeline = timeline
        chart_risks = full_point_risks

    # ── Clinical enrichment ──
    first_cr = chart_timeline[0]['creatinine'] if chart_timeline else None
    last_cr  = chart_timeline[-1]['creatinine'] if chart_timeline else None
    delta    = entry['delta']

    # ICU timing
    first_ct = entry.get('first_charttime')
    last_ct  = entry.get('last_charttime')
    icu_day  = None
    if first_ct and last_ct:
        try:
            t0 = datetime.fromisoformat(first_ct.replace(' ', 'T'))
            t1 = datetime.fromisoformat(last_ct.replace(' ', 'T'))
            icu_day = max(1, int((t1 - t0).total_seconds() / 86400) + 1)
        except Exception:
            pass

    # KDIGO stage
    ratio = (last_cr / first_cr) if first_cr and first_cr > 0 and last_cr else 1.0
    if last_cr and last_cr >= 4.0 and delta >= 0.5:
        kdigo_stage = 'Stage 3'
    elif ratio >= 3.0:
        kdigo_stage = 'Stage 3'
    elif ratio >= 2.0:
        kdigo_stage = 'Stage 2'
    elif delta >= 0.3 or ratio >= 1.5:
        kdigo_stage = 'Stage 1'
    else:
        kdigo_stage = 'No AKI'

    # Risk trend
    risk_trend = 'Stable'
    risk_map = {'High': 2, 'Medium': 1, 'Low': 0}
    if len(full_point_risks) >= 2:
        recent = risk_map.get(full_point_risks[-1], 0)
        prev   = risk_map.get(full_point_risks[-2], 0)
        if recent > prev:
            risk_trend = 'Worsening'
        elif recent < prev:
            risk_trend = 'Improving'

    # Alert narrative
    reasons = []
    if delta >= 0.3 and first_cr and last_cr:
        reasons.append(
            f'Creatinine increased from {first_cr:.2f} to {last_cr:.2f} mg/dL '
            f'(delta {delta:.2f} mg/dL within 48 hours).'
        )
    elif delta >= 0.15 and first_cr and last_cr:
        reasons.append(
            f'Creatinine rose from {first_cr:.2f} to {last_cr:.2f} mg/dL '
            f'(delta {delta:.2f} mg/dL), approaching KDIGO threshold.'
        )
    elif first_cr and last_cr:
        reasons.append(
            f'Creatinine stable at {last_cr:.2f} mg/dL '
            f'(baseline {first_cr:.2f} mg/dL, delta {delta:.2f} mg/dL).'
        )
    if entry.get('f'):
        reasons.append('Active infection is present.')
    if entry.get('dialysis'):
        reasons.append('Patient is on dialysis.')
    if entry.get('esrd'):
        reasons.append('End-stage renal disease (ESRD) noted.')
    if entry.get('surgery'):
        reasons.append('Recent surgery noted.')
    alert_reason = ' '.join(reasons) if reasons else 'No specific alert criteria identified.'

    return {
        'name': entry['n'],
        'active_infection': entry['f'],
        'risk_level': entry['risk'],
        'delta': entry['delta'],
        'timeline': chart_timeline,
        'pointRisks': chart_risks,
        'allTimeline': timeline,
        'allPointRisks': full_point_risks,
        'isDownsampled': len(timeline) > MAX_CHART_POINTS,
        'fullReadingCount': len(timeline),
        'readingCount': entry['c'],
        'firstCr': first_cr,
        'lastCr': last_cr,
        'anomaly': entry.get('anomaly'),
        'icu_admit_time': first_ct,
        'last_update_time': last_ct,
        'icu_day': icu_day,
        'kdigo_stage': kdigo_stage,
        'risk_trend': risk_trend,
        'alert_reason': alert_reason,
        'esrd': entry.get('esrd', False),
        'dialysis': entry.get('dialysis', False),
        'surgery': entry.get('surgery', False),
    }


db_path = os.path.join(BASE_DIR, 'aki_database.db')


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/patients')
def api_patients():
    raw = query_clinical_events()
    by_subject = {}
    for e in raw:
        sid = e['i']
        last = max(r['t'] for r in e['t'])
        if sid not in by_subject or last > by_subject[sid][1]:
            by_subject[sid] = (e, last)
    summaries = []
    for e, _ in by_subject.values():
        detail = process_patient(e)
        summaries.append({
            'pid': f'P{e["i"]}',
            'name': detail['name'],
            'risk_level': detail['risk_level'],
            'active_infection': detail['active_infection'],
            'readingCount': detail['readingCount'],
            'firstCr': detail['firstCr'],
            'lastCr': detail['lastCr'],
            'delta': detail['delta'],
            'anomaly': detail['anomaly'],
        })
    return jsonify(summaries)


@app.route('/api/patients/summary')
def api_patients_summary():
    anomaly_filter = request.args.get('anomaly')

    base = os.path.dirname(os.path.abspath(__file__))
    db = os.path.join(base, 'aki_database.db')
    conn = sqlite3.connect(db)
    try:
        cursor = conn.execute("""
            SELECT subject_id, icustay_id, charttime, valuenum,
                   has_esrd, had_dialysis
            FROM clinical_events
            WHERE valuenum IS NOT NULL
            ORDER BY subject_id, icustay_id, charttime
        """)
        rows = cursor.fetchall()
    finally:
        conn.close()

    groups = {}
    for sid, icu, charttime, valuenum, has_esrd, had_dialysis in rows:
        key = (sid, icu)
        if key not in groups:
            groups[key] = []
        groups[key].append({
            't': charttime,
            'v': valuenum,
            'icu': icu,
            'esrd': bool(has_esrd),
            'dialysis': bool(had_dialysis),
        })

    by_subject = {}
    for (sid, icu), readings in groups.items():
        if not readings:
            continue

        timestamps = []
        for r in readings:
            dt = datetime.fromisoformat(r['t'].replace(' ', 'T'))
            timestamps.append(dt)

        ms_per_48h = timedelta(hours=48)
        max_delta = 0.0
        point_risks = []

        for i, r in enumerate(readings):
            cur_val = r['v']
            cur_time = timestamps[i]
            window_min = cur_val
            for j in range(i, -1, -1):
                if cur_time - timestamps[j] > ms_per_48h:
                    break
                if readings[j]['v'] < window_min:
                    window_min = readings[j]['v']
            d = cur_val - window_min
            if d > max_delta:
                max_delta = d
            point_risks.append('High' if d >= 0.3 else 'Medium' if d >= 0.15 else 'Low')

        risk = 'High' if max_delta >= 0.3 else 'Medium' if max_delta >= 0.15 else 'Low'

        dialysis = any(r.get('dialysis') for r in readings)
        esrd = any(r.get('esrd') for r in readings)
        anomaly = 'Dialysis Protocol' if dialysis else 'ESRD Baseline' if esrd else None

        if anomaly_filter is not None:
            if anomaly_filter.lower() == 'none':
                if anomaly is not None:
                    continue
            elif anomaly is None or anomaly.lower() != anomaly_filter.lower():
                continue

        last_charttime = readings[-1]['t']
        entry = {
            'i': int(sid),
            'n': f'Subject {sid}',
            'c': len(readings),
            'risk': risk,
            'delta': round(max_delta, 2),
            'anomaly': anomaly,
            'icu': int(icu) if icu is not None else None,
            'firstCr': readings[0]['v'],
            'lastCr': readings[-1]['v'],
        }

        if sid not in by_subject or last_charttime > by_subject[sid][1]:
            by_subject[sid] = (entry, last_charttime)

    summaries = []
    for v in by_subject.values():
        t = v[0]
        summaries.append({
            'pid': f'P{t["i"]}',
            'name': t['n'],
            'risk_level': t['risk'],
            'active_infection': False,
            'readingCount': t['c'],
            'firstCr': round(t['firstCr'], 2),
            'lastCr': round(t['lastCr'], 2),
            'delta': t['delta'],
            'anomaly': t['anomaly'],
        })

    return jsonify(summaries)


@app.route('/api/patients/<pid>')
def api_patient_detail(pid):
    try:
        subject_id = int(pid.lstrip('P'))
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid patient ID'}), 400

    raw = query_clinical_events(subject_id=subject_id)
    if not raw:
        return jsonify({'error': 'Patient not found'}), 404

    best = max(raw, key=lambda e: max(r['t'] for r in e['t']))
    detail = process_patient(best)
    return jsonify(detail)


@app.route('/api/data/ingest', methods=['POST'])
def data_ingest():
    if 'file' in request.files:
        file = request.files['file']
        df = pd.read_csv(file)
        df.columns = [c.lower() for c in df.columns]
        required = {'subject_id', 'icustay_id', 'charttime', 'valuenum'}
        missing = required - set(df.columns)
        if missing:
            return jsonify({"error": f"Missing columns: {', '.join(sorted(missing))}"}), 400
        conn = sqlite3.connect(db_path)
        try:
            df.to_sql('clinical_events', conn, if_exists='append', index=False)
        finally:
            conn.close()
        return jsonify({"status": "success", "message": "Data successfully ingested"})

    if request.json:
        data = request.json
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("""
                INSERT INTO clinical_events
                    (source_table, subject_id, hadm_id, icustay_id, itemid,
                     charttime, value, valuenum, additional_info,
                     has_esrd, had_dialysis, had_surgery)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data.get('SOURCE_TABLE'),
                data.get('SUBJECT_ID'),
                data.get('HADM_ID'),
                data.get('ICUSTAY_ID'),
                data.get('ITEMID'),
                data.get('CHARTTIME'),
                data.get('VALUE'),
                data.get('VALUENUM'),
                data.get('ADDITIONAL_INFO'),
                data.get('HAS_ESRD'),
                data.get('HAD_DIALYSIS'),
                data.get('HAD_SURGERY'),
            ))
            conn.commit()
        finally:
            conn.close()
        return jsonify({"status": "success", "message": "Data successfully ingested"})

    return jsonify({"error": "No file or JSON data provided"}), 400


@app.route('/api/patient-info/<int:subject_id>')
def api_patient_info(subject_id):
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute("""
            SELECT source_table, hadm_id, icustay_id, itemid,
                   additional_info, has_esrd, had_dialysis, had_surgery
            FROM clinical_events
            WHERE subject_id = ?
            ORDER BY charttime DESC
            LIMIT 1
        """, (subject_id,))
        row = cursor.fetchone()
    finally:
        conn.close()

    if row is None:
        return jsonify({'exists': False}), 404

    return jsonify({
        'exists': True,
        'source_table': row[0],
        'hadm_id': row[1],
        'icustay_id': row[2],
        'itemid': row[3],
        'additional_info': row[4],
        'has_esrd': bool(row[5]),
        'had_dialysis': bool(row[6]),
        'had_surgery': bool(row[7]),
    })


if __name__ == '__main__':
    app.run(debug=True)
