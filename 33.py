import pandas as pd

print("Loading existing master dataset...")
# 1. Load your existing enhanced dataset
df_main = pd.read_csv('AKI_RESEARCH_MASTER_DATA_ENHANCED.csv')

# 2. Define the new test patients exactly matching your column structure
test_data = [
    ['CHARTEVENTS', 9001, 50001, 60001, 50912, '2026-06-01 08:00:00', 1.0, 1.0, 'Test Patient 1 - Normal', False, False, False],
    ['CHARTEVENTS', 9001, 50001, 60001, 50912, '2026-06-01 20:00:00', 1.1, 1.1, 'Test Patient 1 - Normal', False, False, False],
    ['CHARTEVENTS', 9001, 50001, 60001, 50912, '2026-06-02 08:00:00', 2.5, 2.5, 'Test Patient 1 - Spike', False, False, False],
    ['CHARTEVENTS', 9002, 50002, 60002, 50912, '2026-06-01 09:00:00', 6.0, 6.0, 'Test Patient 2 - ESRD', True, False, False],
    ['CHARTEVENTS', 9002, 50002, 60002, 50912, '2026-06-01 21:00:00', 6.2, 6.2, 'Test Patient 2 - ESRD', True, False, False],
    ['CHARTEVENTS', 9002, 50002, 60002, 50912, '2026-06-02 09:00:00', 6.1, 6.1, 'Test Patient 2 - ESRD', True, False, False],
    ['CHARTEVENTS', 9003, 50003, 60003, 50912, '2026-06-01 10:00:00', 4.5, 4.5, 'Test Patient 3 - Dialysis', False, True, False],
    ['CHARTEVENTS', 9003, 50003, 60003, 50912, '2026-06-01 16:00:00', 0.8, 0.8, 'Test Patient 3 - Dialysis', False, True, False],
    ['CHARTEVENTS', 9003, 50003, 60003, 50912, '2026-06-02 10:00:00', 3.5, 3.5, 'Test Patient 3 - Dialysis', False, True, False],
    ['CHARTEVENTS', 9004, 50004, 60004, 50912, '2026-06-01 11:00:00', 3.0, 3.0, 'Test Patient 4 - Surgery', False, False, True],
    ['CHARTEVENTS', 9004, 50004, 60004, 50912, '2026-06-02 11:00:00', 1.2, 1.2, 'Test Patient 4 - Surgery', False, False, True]
]

# 3. Ensure the columns match exactly
columns = df_main.columns.tolist()
df_test = pd.DataFrame(test_data, columns=columns)

# 4. Concatenate the original data with the test data
print("Merging test patients...")
df_final = pd.concat([df_main, df_test], ignore_index=True)

# 5. Export to a brand new final CSV
output_filename = 'AKI_RESEARCH_MASTER_DATA_FINAL.csv'
df_final.to_csv(output_filename, index=False)
print(f"Success! Your new file '{output_filename}' is ready.")  