"""Task 17.2: acquired anthropometric data + field dictionary.

Only publicly accessible statistics were collected without registration/purchase/application.
- AIST 1991-92 public statistics pages (HTML menus + GIF tables) downloaded and read manually.
- Size Korea 8th report/data download returned HTTP 401 without login -> NOT acquired (not registered).
- GB/T 10000-2023 / GB/T 1335.2-2008 official abstracts have no numeric tables; full text copyrighted -> NOT acquired.
- No individual-level data; no joint distribution/correlations available from AIST public tables.
"""
import os, json, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'out', 'data')
os.makedirs(OUT, exist_ok=True)

dictionary = [
    {"field": "height_cm", "definition": "stature / 身長; floor to vertex (B1)", "unit": "cm", "source_field": "AIST B1 (mm/10)"},
    {"field": "weight_kg", "definition": "body weight (N1)", "unit": "kg", "source_field": "AIST N1"},
    {"field": "bust_cm", "definition": "chest circumference at nipple height, quiet respiration, female measured without bra (F5-2)", "unit": "cm", "source_field": "AIST F5-2 (mm/10)"},
    {"field": "waist_cm", "definition": "torso waist circumference at midpoint between lowest rib and iliac crest (F10)", "unit": "cm", "source_field": "AIST F10 (mm/10)"},
    {"field": "min_waist_cm", "definition": "minimum abdominal circumference (F11)", "unit": "cm", "source_field": "AIST F11"},
    {"field": "hip_cm", "definition": "buttock circumference at most posterior protrusion (F14)", "unit": "cm", "source_field": "AIST F14 (mm/10)"},
    {"field": "shoulder_breadth_cm", "definition": "biacromial breadth between acromion points, caliper (D7)", "unit": "cm", "source_field": "AIST D7 (mm/10)"},
    {"field": "hip_breadth_cm", "definition": "hip breadth at widest point (D6)", "unit": "cm", "source_field": "AIST D6"},
    {"field": "waist_breadth_cm", "definition": "waist breadth at minimum waist (D8)", "unit": "cm", "source_field": "AIST D8"},
    {"field": "waist_depth_cm", "definition": "waist depth (front-back) at minimum waist (E3)", "unit": "cm", "source_field": "AIST E3"},
    {"field": "thigh_cm", "definition": "thigh circumference at maximum bulge perpendicular to long axis (F17)", "unit": "cm", "source_field": "AIST F17 (mm/10)"},
    {"field": "knee_cm", "definition": "knee circumference at patella centre (F19)", "unit": "cm", "source_field": "AIST F19"},
    {"field": "calf_cm", "definition": "maximum calf circumference (F20)", "unit": "cm", "source_field": "AIST F20"},
    {"field": "ankle_cm", "definition": "minimum ankle circumference (F21)", "unit": "cm", "source_field": "AIST F21"},
    {"field": "leg_length_cm", "definition": "NOT directly published in acquired tables; inseam/crotch height not in AIST F-groups used; missing", "unit": "cm", "source_field": None},
    {"field": "torso_length_cm", "definition": "NOT directly published in acquired tables; missing", "unit": "cm", "source_field": None},
]

# All numeric values below are from AIST 1991-92 public statistics GIFs (F/B/D/E/N groups), young adults female (18-29).
aist_young_female = {
    "source": "AIST Anthropometric Database 1991-92 (Kouchi & Mochimaru 2005, H16PRO 287) public statistics tables",
    "population": "Japanese young adult females aged 18-29 (students in Tokyo per database description); NOT Chinese, NOT all East Asia",
    "method": "Martin-type direct anthropometry; right side measured where bilateral",
    "data_type": "marginal summary statistics only (N, mean, SD, percentiles, min, max); no individual rows, no correlations, no 3D meshes",
    "items": {
        "height_cm": {"N": 203, "mean": 159.13, "sd": 5.303, "p5": 151.12, "p50": 158.8, "p95": 169.51, "min": 144.6, "max": 173.5, "id": "B1"},
        "weight_kg": {"N": 203, "mean": 52.6, "sd": 6.22, "p5": 44.7, "p50": 51.6, "p95": 63.0, "min": 40.1, "max": 87.8, "id": "N1"},
        "bust_cm": {"N": 203, "mean": 83.30, "sd": 4.981, "p5": 76.01, "p50": 83.10, "p95": 91.99, "min": 74.50, "max": 106.20, "id": "F5-2"},
        "waist_cm": {"N": 202, "mean": 65.79, "sd": 5.060, "p5": 58.90, "p50": 64.90, "p95": 74.90, "min": 54.10, "max": 88.00, "id": "F10"},
        "min_waist_cm": {"N": 202, "mean": 64.22, "sd": 4.733, "p5": 58.11, "p50": 63.05, "p95": 71.78, "min": 53.9, "max": 84.5, "id": "F11"},
        "hip_cm": {"N": 203, "mean": 89.84, "sd": 4.269, "p5": 84.02, "p50": 89.20, "p95": 96.48, "min": 79.0, "max": 104.6, "id": "F14"},
        "shoulder_breadth_cm": {"N": 202, "mean": 35.88, "sd": 1.419, "p5": 33.50, "p50": 35.80, "p95": 38.20, "min": 31.90, "max": 40.20, "id": "D7"},
        "hip_breadth_cm": {"N": 201, "mean": 33.07, "sd": 1.625, "p5": 30.6, "p50": 33.1, "p95": 35.9, "min": 28.6, "max": 37.3, "id": "D6"},
        "waist_breadth_cm": {"N": 201, "mean": 23.55, "sd": 1.586, "p5": 21.4, "p50": 23.2, "p95": 26.2, "min": 18.0, "max": 28.0, "id": "D8"},
        "waist_depth_cm": {"N": 202, "mean": 16.62, "sd": 1.625, "p5": 14.51, "p50": 16.4, "p95": 19.7, "min": 13.1, "max": 22.2, "id": "E3"},
        "thigh_cm": {"N": 202, "mean": 52.79, "sd": 3.626, "p5": 47.22, "p50": 52.8, "p95": 59.09, "min": 44.3, "max": 67.9, "id": "F17"},
        "knee_cm": {"N": 201, "mean": 34.54, "sd": 1.664, "p5": 32.2, "p50": 34.5, "p95": 37.7, "min": 31.1, "max": 40.0, "id": "F19"},
        "calf_cm": {"N": 203, "mean": 33.81, "sd": 2.140, "p5": 30.71, "p50": 33.6, "p95": 37.0, "min": 29.3, "max": 42.5, "id": "F20"},
        "ankle_cm": {"N": 203, "mean": 20.44, "sd": 1.173, "p5": 19.0, "p50": 20.5, "p95": 22.3, "min": 17.7, "max": 24.0, "id": "F21"},
    },
    "notes": [
        "Only marginal distributions are available; no covariance/correlation, no individual records, no joint percentiles.",
        "Leg length and torso length are not present in the acquired AIST tables and are marked missing (not fabricated).",
        "AIST page states public statistics linked from the item pages require no application/consent form; citation requested; commercial-use terms not explicitly confirmed.",
        "Individual-level data (Excel/CSV) requires email application to AIST public-data contact + questionnaire + consent form; not requested in this round.",
    ],
}

access_log = [
    {"source": "GB/T 10000-2023 中国成年人人体尺寸", "url": "https://openstd.samr.gov.cn/bzgk/gb/std_list?p.p2=GB%2FT%2010000", "status": "abstract only; standard text copyrighted/not publicly downloadable; no numeric tables on official abstract; not purchased", "usable": "no numeric values acquired"},
    {"source": "GB/T 1335.2-2008 服装号型 女子", "url": "https://openstd.samr.gov.cn/bzgk/gb/std_list?p.p2=GB%2FT%201335.2-2008", "status": "metadata only; no numeric tables acquired", "usable": "no numeric values acquired"},
    {"source": "Size Korea 8th survey report/data", "url": "https://sizekorea.kr/human-info/meas-report?measDegree=8 ; https://sizekorea.kr/human-info/meas-report/download", "status": "public pages accessible over HTTPS with relaxed CA verification; report/data download endpoint returns HTTP 401 Unauthorized without login; 3D shape download requires login/terms acceptance", "usable": "NOT acquired; registration not performed (report to owner before registering)"},
    {"source": "AIST 1991-92 Anthropometric Database public statistics", "url": "https://www.airc.aist.go.jp/dhrt/91-92/index.html ; https://www.airc.aist.go.jp/dhrt/91-92/data/list.html", "status": "public web pages and GIF statistics tables downloaded without application (123 tables in out/data/aist_gif/)", "usable": "young adult female marginal summary statistics used for Method C partial prior"},
    {"source": "AIST individual data package", "url": "https://www.airc.aist.go.jp/dhrt/91-92/index.html#section4", "status": "free but requires email application, questionnaire and consent form", "usable": "NOT requested (requires owner approval to submit application)"},
    {"source": "SizeChina", "url": "https://www.sizechina.com/", "status": "commercial license (PolyU); not acquired", "usable": "head/face only; not relevant to body geometry"},
    {"source": "AIST 1997-98 / 2003 HQL", "url": "https://www.airc.aist.go.jp/dhrt/97-98/index.html", "status": "individual data application; 2003 HQL page unreachable (HTTP 500) during probe; not acquired", "usable": "no numeric values acquired"},
]

acq = {
    "built_at": datetime.date.today().isoformat(),
    "acquired_datasets": [aist_young_female],
    "not_acquired": access_log,
    "joint_distribution_available": False,
    "field_dictionary": dictionary,
    "limitations": [
        "No Chinese national female numeric data obtained; GB/T 10000-2023 not publicly available.",
        "No Korean Size Korea 8th statistics/meshes obtained (login required, not registered).",
        "Only Japanese AIST 1991-92 young adult female marginal statistics obtained; dated 1991-92, n~203 per item, one segment (students, Tokyo).",
        "Marginal SDs/percentiles are NOT assumed independent; no synthetic joint distribution is built from them.",
        "Method C uses AIST marginals only for initialization and plausibility bounds, not as a joint population model or 'standard Asian woman'.",
    ],
}

json.dump(dictionary, open(os.path.join(OUT, 'asia_data_dictionary.json'), 'w'), ensure_ascii=False, indent=1)
json.dump(acq, open(os.path.join(OUT, 'acquired_anthropometry.json'), 'w'), ensure_ascii=False, indent=1)
print('wrote data files', len(dictionary), 'fields;', len(access_log), 'access records')
