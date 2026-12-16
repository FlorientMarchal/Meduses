import os
import pandas as pd
import h3
import mysql.connector

db_config = {
    'host': os.environ.get('DB_HOST', '127.0.0.1'),
    'port': int(os.environ.get('DB_PORT', '8889')),
    'user': os.environ.get('DB_USER', 'root'),
    'password': os.environ.get('DB_PASSWORD', 'root'),
    'database': os.environ.get('DB_NAME', 'meduses')
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
csv = os.path.join(BASE_DIR, "..", "data", "BD_Cnidaria_Ctenophora.csv")

df = pd.read_csv(csv, sep=";", na_values=['NA', '', 'null', 'NULL'], low_memory=False)
df.columns = df.columns.str.strip()

for col in df.select_dtypes(include=['object', 'string']).columns:
    df[col] = df[col].astype(str).str.strip()
    df[col] = df[col].replace({'nan': None, 'None': None})

df = df.dropna(subset=['Fieldwork_year_value', 'Fieldwork_month_value', 'Fieldwork_day_value'])
df['Fieldwork_year_value'] = df['Fieldwork_year_value'].astype(int)
df['Fieldwork_month_value'] = df['Fieldwork_month_value'].astype(int)
df['Fieldwork_day_value'] = df['Fieldwork_day_value'].astype(int)
df = df[(df['Fieldwork_year_value'] >= 2004) & (df['Fieldwork_year_value'] <= 2026)]

def get_h3(lat, lng, res):
    if pd.notna(lat) and pd.notna(lng):
        return h3.latlng_to_cell(float(lat), float(lng), res)

for res in range(10):
    df[f'h3_res{res}'] = df.apply(lambda row: get_h3(row['Sampling_station_latitude_value'], row['Sampling_station_longitude_value'], res), axis=1)

def clean_value(val, is_int=False, is_float=False):
    if pd.isna(val) or val is None or str(val).strip().lower() in ['nan', 'none', '']:
        return None
    if is_int:
        return int(float(val))
    if is_float:
        return float(val)
    return str(val).strip()

conn = mysql.connector.connect(**db_config)
cursor = conn.cursor()


taxa_df = df[['WORMS_ID', 'WORMS_phylum', 'WORMS_class', 'WORMS_order', 'WORMS_family', 'WORMS_genus', 'WORMS_species']].drop_duplicates(subset=['WORMS_ID'])
query_taxa = """
    INSERT IGNORE INTO Taxonomie
    (worms_id, worms_phylum, worms_class, worms_order, worms_family, worms_genus, worms_species)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
"""
taxa_data = [tuple(clean_value(v) for v in row) for row in taxa_df.to_numpy()]
cursor.executemany(query_taxa, taxa_data)

proj_df = df[['Project_ID', 'Project_name', 'Source', 'Record_origin', 'License', 'Project_beginning_date', 'Project_end_date']].drop_duplicates(subset=['Project_ID'])
query_proj = """
    INSERT IGNORE INTO Projet
    (project_id, project_name, source, record_origin, license, beginning_date, end_date)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
"""
proj_data = []
for _, row in proj_df.iterrows():
    proj_data.append((
        clean_value(row['Project_ID']),
        clean_value(row['Project_name']),
        clean_value(row['Source']),
        clean_value(row['Record_origin']),
        clean_value(row['License']),
        clean_value(row['Project_beginning_date'], is_int=True),
        clean_value(row['Project_end_date'], is_int=True)
    ))
cursor.executemany(query_proj, proj_data)

station_df = df[[
    'Sampling_station_ID',
    'Sampling_station_latitude_value',
    'Sampling_station_longitude_value',
    'Sampling_station_ecoregion',
    'h3_res0',
    'h3_res1',
    'h3_res2',
    'h3_res3',
    'h3_res4',
    'h3_res5',
    'h3_res6',
    'h3_res7',
    'h3_res8',
    'h3_res9'
]].drop_duplicates(subset=['Sampling_station_ID'])

query_station = """
    INSERT IGNORE INTO station
    (station_id, latitude, longitude, ecoregion, h3_res0, h3_res1, h3_res2, h3_res3, h3_res4, h3_res5, h3_res6, h3_res7, h3_res8, h3_res9)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
        latitude = VALUES(latitude),
        longitude = VALUES(longitude),
        ecoregion = VALUES(ecoregion),
        h3_res0 = VALUES(h3_res0),
        h3_res1 = VALUES(h3_res1),
        h3_res2 = VALUES(h3_res2),
        h3_res3 = VALUES(h3_res3),
        h3_res4 = VALUES(h3_res4),
        h3_res5 = VALUES(h3_res5),
        h3_res6 = VALUES(h3_res6),
        h3_res7 = VALUES(h3_res7),
        h3_res8 = VALUES(h3_res8),
        h3_res9 = VALUES(h3_res9)
"""
station_data = []
for _, row in station_df.iterrows():
    station_data.append((
        clean_value(row['Sampling_station_ID']),
        clean_value(row['Sampling_station_latitude_value'], is_float=True),
        clean_value(row['Sampling_station_longitude_value'], is_float=True),
        clean_value(row['Sampling_station_ecoregion']),
        clean_value(row['h3_res0']),
        clean_value(row['h3_res1']),
        clean_value(row['h3_res2']),
        clean_value(row['h3_res3']),
        clean_value(row['h3_res4']),
        clean_value(row['h3_res5']),
        clean_value(row['h3_res6']),
        clean_value(row['h3_res7']),
        clean_value(row['h3_res8']),
        clean_value(row['h3_res9'])
    ))
cursor.executemany(query_station, station_data)

query_obs = """
    INSERT INTO Observation
    (record_id, fieldwork_id, fieldwork_year, fieldwork_month, fieldwork_day, presence_absence, worms_id, station_id, project_id)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE presence_absence = VALUES(presence_absence)
"""
def presence(val):
    p = clean_value(val, is_int=True)
    return 1 if p is None else p
obs_data = []
for _, row in df.iterrows():
    obs_data.append((
        clean_value(row['Jellyfish_record_ID']),
        clean_value(row['Fieldwork_ID']),
        clean_value(row['Fieldwork_year_value'], is_int=True),
        clean_value(row['Fieldwork_month_value'], is_int=True),
        clean_value(row['Fieldwork_day_value'], is_int=True),
        presence(row['Presence_Absence']),
        clean_value(row['WORMS_ID']),
        clean_value(row['Sampling_station_ID']),
        clean_value(row['Project_ID'])
    ))
cursor.executemany(query_obs, obs_data)

conn.commit()
print("ok")
cursor.close()
conn.close()