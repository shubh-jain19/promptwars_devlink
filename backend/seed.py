import hashlib
import random
from datetime import datetime, timedelta, timezone
from database import SessionLocal, init_db
from models import (
    Department,
    User,
    Ward,
    Complaint,
    RootCauseCluster,
    PreventiveAction,
    CommunityConfirmation,
    ComplaintFeedback,
    AuditLog,
    Notification,
)
from auth import hash_password
from ai.classifier import classifier_service
from ai.semantic import encode_texts
from ai.clustering import discover_clusters_from_complaints
from ai.predictor import recurrence_predictor
from ai.sentiment import analyze_feedback_sentiment


DEPARTMENTS_DATA = [
    ("DEPT-WAT", "Water Supply & Jal Board", "जल आपूर्ति विभाग", "Water Supply", "Chief Hydraulic Engineer", 36, 14),
    ("DEPT-SAN", "Sanitation & Drainage", "स्वच्छता एवं जल निकासी", "Sanitation & Drainage", "Sanitation Commissioner", 48, 16),
    ("DEPT-RDS", "Roads & Public Works", "सड़क एवं लोक निर्माण", "Roads & Potholes", "Executive Engineer (Roads)", 72, 12),
    ("DEPT-ELC", "Electricity & Streetlights", "विद्युत एवं स्ट्रीटलाइट", "Electricity & Streetlights", "Grid Nodal Officer", 24, 10),
    ("DEPT-HLT", "Public Health & Sanitation", "जन स्वास्थ्य विभाग", "Public Health", "Chief Medical Officer", 24, 8),
    ("DEPT-TRF", "Traffic & Urban Transport", "यातायात एवं परिवहन", "Transport & Traffic", "Traffic Mobility Lead", 48, 8),
    ("DEPT-REV", "Revenue & Civic Records", "राजस्व एवं नागरिक अभिलेख", "Revenue & Civic Docs", "Civic Registrar", 96, 6),
    ("DEPT-ENV", "Environment & Pollution Control", "पर्यावरण एवं प्रदूषण नियंत्रण", "Environment & Noise", "Environmental Officer", 48, 6),
]

WARDS_DATA = [
    ("W-01", "Rajendra Nagar", "राजेंद्र नगर", "Central Zone", 28.6379, 77.1844, 52000, "Mixed residential & commercial main lines"),
    ("W-02", "Karol Bagh", "करोल बाग", "Central Zone", 28.6519, 77.1909, 64000, "High-density market & older storm drains"),
    ("W-03", "Civil Lines", "सिविल लाइंस", "North Zone", 28.6769, 77.2248, 41000, "Institutional corridor & mature tree canopy"),
    ("W-04", "Lajpat Nagar", "लाजपत नगर", "South Zone", 28.5677, 77.2433, 58000, "Heavy arterial traffic & asphalt wear"),
    ("W-05", "Rohini Sector 7", "रोहिणी सेक्टर 7", "North-West Zone", 28.7145, 77.1165, 72000, "Planned grid with aging streetlighting"),
    ("W-06", "Dwarka Sector 10", "द्वारका सेक्टर 10", "West Zone", 28.5812, 77.0589, 67000, "Sub-city feeder pipes & metro interchange"),
    ("W-07", "Laxmi Nagar", "लक्ष्मी नगर", "East Zone", 28.6304, 77.2772, 79000, "Dense market alleys & monsoon drainage choke points"),
    ("W-08", "Mayur Vihar Phase 1", "मयूर विहार फेज़ 1", "East Zone", 28.6096, 77.2943, 55000, "Residential blocks & park perimeter roads"),
    ("W-09", "Saket", "साकेत", "South Zone", 28.5245, 77.2066, 49000, "Hospital hub & secondary power distribution"),
    ("W-10", "Janakpuri", "जनकपुरी", "West Zone", 28.6219, 77.0878, 61000, "District center traffic & municipal water boost"),
    ("W-11", "Shahdara", "शाहदरा", "North-East Zone", 28.6736, 77.2896, 75000, "High population density & legacy sewer lines"),
    ("W-12", "Jal Vihar Sector 4", "जल विहार सेक्टर 4", "South-East Zone", 28.5742, 77.2615, 68000, "300mm main water distribution trunk & pressure zone"),
]

CATEGORY_TEMPLATES = {
    "Water Supply": [
        ("Low tap water pressure in morning supply hours", "Morning municipal water supply pressure has dropped drastically; upper floor tanks remain empty.", "High", 4),
        ("Leaking main distribution pipe near junction", "Continuous clean water wastage from a cracked underground feeder joint flooding the lane.", "Critical", 5),
        ("Muddy and contaminated drinking water in taps", "Tap water smells foul and appears turbid brown since yesterday evening, risking waterborne illness.", "Critical", 5),
        ("पीने के पानी की पाइपलाइन में भारी रिसाव", "मुख्य पाइप से लगातार पानी बह रहा है और घरों में सप्लाई बहुत कम आ रही है।", "High", 4),
        ("No municipal water supply for past 48 hours", "Entire block has received zero water supply for two consecutive days; residents need emergency tanker.", "Critical", 5),
    ],
    "Sanitation & Drainage": [
        ("Overflowing storm drain near main market chowk", "Blocked stormwater drain is overflowing onto the footpath with foul sewage water.", "Critical", 5),
        ("Garbage collection tipper skipped lane for 4 days", "Community bins are overflowing with uncollected household waste attracting stray animals.", "High", 4),
        ("Choked residential sewer manhole backflow", "Sewerage manhole is clogged and dirty water is backing up into ground floor courtyards.", "Critical", 5),
        ("बाजार के पास नाली जाम और गंदा पानी जमा", "सफाई न होने के कारण नाली का पानी सड़क पर भर गया है और तेज बदबू आ रही है।", "High", 4),
    ],
    "Roads & Potholes": [
        ("Deep potholes on arterial road after recent rain", "Large crater-like potholes near the bus stop caused two scooter skids this morning.", "Critical", 5),
        ("Missing manhole cover on busy evening lane", "Uncovered storm manhole on the carriageway poses severe hazard to pedestrians and cyclists.", "Critical", 5),
        ("Broken footpath tiles and uneven road shoulder", "Senior citizens struggle to walk due to uprooted concrete kerb stones.", "Medium", 3),
        ("मुख्य सड़क पर बड़े गड्ढे मरम्मत की आवश्यकता", "बरसात के बाद सड़क पूरी तरह उखड़ गई है और यातायात बाधित हो रहा है।", "High", 4),
    ],
    "Electricity & Streetlights": [
        ("Entire residential lane streetlights non-functional", "14 LED street poles have been dark for 10 days creating safety risks at night.", "High", 4),
        ("Sparking feeder pillar box near transformer", "Loose high-tension jumper wire emits sparks every evening during peak load.", "Critical", 5),
        ("Frequent voltage fluctuations damaging appliances", "Unstable voltage and repeated 3-hour night blackouts in Block C.", "High", 4),
        ("गली की स्ट्रीटलाइट दो सप्ताह से बंद है", "अंधेरा होने के कारण शाम के बाद पैदल चलना असुरक्षित हो गया है।", "Medium", 3),
    ],
    "Public Health": [
        ("Stagnant rainwater breeding mosquitoes no fogging", "Open plot holds stagnant water and dengue cases are reported nearby; immediate larvicidal spray needed.", "Critical", 5),
        ("Primary civic dispensary out of fever test kits", "Local municipal clinic lacks rapid diagnostic kits and doctor attendance is irregular.", "High", 4),
        ("डेंगू और मच्छरों के लिए फॉगिंग की मांग", "कॉलोनी में मच्छरों का प्रकोप बढ़ गया है कृपया तुरंत फॉगिंग कराई जाए।", "High", 4),
    ],
    "Transport & Traffic": [
        ("Traffic signal stuck on flashing amber at crossing", "Dead intersection controller causes severe 40-minute peak-hour gridlock.", "High", 4),
        ("Illegal commercial parking blocking bus feeder bay", "Encroachment forces commuters onto live traffic lanes during office rush.", "Medium", 3),
    ],
    "Revenue & Civic Docs": [
        ("Property tax portal double billing discrepancy", "Paid annual assessment shows pending arrears with penalty notice.", "Medium", 3),
        ("Birth certificate correction delayed over 30 days", "Application submitted at zonal counter still awaits digital verification.", "Low", 2),
    ],
    "Environment & Noise": [
        ("Night-time open plastic and dry leaf burning", "Thick acrid smoke spreads across residential apartments every night around 11 PM.", "High", 4),
        ("Excessive construction dust without green net", "Demolition site violates dust suppression norms near primary school.", "Medium", 3),
    ],
}

WARD12_WATER_BASELINE_VARIANTS = [
    ("Ward 12 Sector 4 main feeder pipeline leaking near gate valve", "Continuous leakage from the 300mm Sector 4 water distribution pipe causing severe pressure drop across Jal Vihar blocks."),
    ("Zero morning water pressure in Jal Vihar Sector 4 lane", "For the third time this month Sector 4 taps run dry because the corroded feeder valve leaks overnight."),
    ("जल विहार सेक्टर 4 में पानी की पाइपलाइन फिर से लीक", "मुख्य वाल्व के पास पाइप फटने से सड़क पर पानी बह रहा है और घरों में पानी नहीं आ रहा।"),
    ("Turbid low-pressure water supply in Ward 12 Sector 4", "Pressure drop along the damaged Sector 4 trunk pipe is pulling silt into morning tap water."),
    ("Recurring water outage in Jal Vihar Block B and C", "Water stops after 15 minutes every morning due to feeder joint leakage near Sector 4 pump house."),
]

WARD12_WATER_POST_VARIANTS = [
    ("Minor meter joint drip reported after Sector 4 valve upgrade", "Individual household ferrule connection has a small drip after pressure normalized following main valve replacement."),
    ("Request pressure balancing check in Jal Vihar tail-end lane", "Supply restored reliably in most blocks, but last 6 houses on tail-end lane see slightly lower flow at 7 AM."),
    ("सेक्टर 4 अंतिम गली में नल प्रेशर जांच अनुरोध", "मुख्य वाल्व बदलने के बाद पानी आ रहा है, केवल अंतिम छोर पर प्रेशर थोड़ा कम है।"),
]


def seed_database(force: bool = False):
    init_db()
    db = SessionLocal()
    try:
        if db.query(Complaint).count() > 0 and not force:
            print("Database already seeded. Skipping.")
            return

        if force:
            for tbl in [
                Notification,
                AuditLog,
                ComplaintFeedback,
                CommunityConfirmation,
                PreventiveAction,
                Complaint,
                RootCauseCluster,
                User,
                Ward,
                Department,
            ]:
                db.query(tbl).delete()
            db.commit()

        rng = random.Random(2026)
        now = datetime.now(timezone.utc)

        # 1. Departments
        depts = {}
        for code, name, name_hi, cat, head, sla, crew in DEPARTMENTS_DATA:
            d = Department(
                code=code,
                name=name,
                name_hi=name_hi,
                category=cat,
                head_title=head,
                sla_hours_default=sla,
                crew_capacity=crew,
            )
            db.add(d)
            depts[cat] = d
        db.flush()

        # 2. Wards
        wards = []
        for wcode, name, name_hi, zone, lat, lng, pop, notes in WARDS_DATA:
            w = Ward(
                ward_code=wcode,
                name=name,
                name_hi=name_hi,
                zone=zone,
                latitude=lat,
                longitude=lng,
                population=pop,
                infrastructure_notes=notes,
            )
            db.add(w)
            wards.append(w)
        db.flush()
        ward_by_code = {w.ward_code: w for w in wards}

        # 3. Demo Users across all 3 portals
        citizen_user = User(
            email="citizen@nivaran.gov.in",
            phone="+91-9810011223",
            full_name="Aarav Sharma (Citizen)",
            role="citizen",
            password_hash=hash_password("Citizen@123"),
            preferred_language="en",
        )
        citizen_user2 = User(
            email="priya.citizen@nivaran.gov.in",
            phone="+91-9810044556",
            full_name="Priya Verma (Citizen)",
            role="citizen",
            password_hash=hash_password("Citizen@123"),
            preferred_language="hi",
        )
        water_officer = User(
            email="water.officer@nivaran.gov.in",
            phone="+91-9811100001",
            full_name="Er. Rajesh Kumar (Water Supply Nodal)",
            role="department",
            department_id=depts["Water Supply"].id,
            password_hash=hash_password("Officer@123"),
            preferred_language="en",
        )
        sanitation_officer = User(
            email="sanitation.officer@nivaran.gov.in",
            phone="+91-9811100002",
            full_name="Meera Nair (Sanitation Nodal)",
            role="department",
            department_id=depts["Sanitation & Drainage"].id,
            password_hash=hash_password("Officer@123"),
            preferred_language="en",
        )
        roads_officer = User(
            email="roads.officer@nivaran.gov.in",
            phone="+91-9811100003",
            full_name="Vikram Singh (Roads Nodal)",
            role="department",
            department_id=depts["Roads & Potholes"].id,
            password_hash=hash_password("Officer@123"),
            preferred_language="en",
        )
        admin_user = User(
            email="admin@nivaran.gov.in",
            phone="+91-9811199999",
            full_name="Dr. Ananya Rao (Civic Commissioner)",
            role="admin",
            password_hash=hash_password("Admin@123"),
            preferred_language="en",
        )
        db.add_all([citizen_user, citizen_user2, water_officer, sanitation_officer, roads_officer, admin_user])
        db.flush()

        complaints_to_insert = []
        seq = 1

        def make_complaint(
            title: str,
            desc: str,
            cat: str,
            ward: Ward,
            created_at: datetime,
            priority: str,
            severity: int,
            status: str,
            is_anon: bool = False,
            citizen_obj: User | None = None,
            reopened_cnt: int = 0,
            conf_cnt: int = 0,
            anomaly: bool = False,
            anomaly_msg: str | None = None,
        ) -> Complaint:
            nonlocal seq
            dept = depts[cat]
            sla_hours = dept.sla_hours_default
            if priority == "Critical":
                sla_hours = max(12, sla_hours // 2)
            sla_deadline = created_at + timedelta(hours=sla_hours)

            is_closed = status in {"Resolved", "Verified Closed"}
            resolved_at = (created_at + timedelta(hours=rng.randint(8, sla_hours + 12))) if is_closed else None
            breached = (not is_closed and sla_deadline < now) or (
                resolved_at is not None and resolved_at > sla_deadline
            )
            esc_level = 2 if (not is_closed and (now - sla_deadline).total_seconds() > 86400) else (1 if (not is_closed and breached) else 0)

            lat = round(ward.latitude + rng.uniform(-0.0085, 0.0085), 6)
            lng = round(ward.longitude + rng.uniform(-0.0085, 0.0085), 6)
            lang = "hi" if any("\u0900" <= ch <= "\u097f" for ch in title) else "en"
            code = f"CPG-2026-{seq:04d}"
            seq += 1

            return Complaint(
                tracking_code=code,
                title=title,
                description=desc,
                language=lang,
                citizen_id=None if is_anon else (citizen_obj.id if citizen_obj else citizen_user.id),
                is_anonymous=is_anon,
                reporter_hash=hashlib.sha256(f"seed-{seq % 35}".encode()).hexdigest()[:16],
                ward_id=ward.id,
                location_text=f"{ward.name}, Block {rng.choice(['A', 'B', 'C', 'D', 'Market'])}",
                latitude=lat,
                longitude=lng,
                category=cat,
                ai_predicted_category=cat,
                ai_category_confidence=round(rng.uniform(0.82, 0.98), 3),
                ai_priority=priority,
                ai_priority_score={"Critical": 0.94, "High": 0.78, "Medium": 0.52, "Low": 0.28}[priority],
                nlp_keywords_json=[cat.split()[0].lower(), ward.name.split()[0].lower()],
                department_id=dept.id,
                status=status,
                severity=severity,
                is_repeat_cluster_member=False,
                sla_deadline=sla_deadline,
                sla_breached=breached,
                escalation_level=esc_level,
                escalated_at=(sla_deadline + timedelta(minutes=30)) if esc_level > 0 else None,
                resolution_notes=(
                    "Field team inspected joint, repaired fault, and restored normal service."
                    if is_closed
                    else None
                ),
                resolved_at=resolved_at,
                citizen_verified=(True if status == "Verified Closed" else None),
                reopened_count=reopened_cnt,
                community_confirmations_count=conf_cnt,
                anomaly_flag=anomaly,
                anomaly_reason=anomaly_msg,
                is_synthetic=True,
                created_at=created_at,
                updated_at=resolved_at or created_at,
            )

        # A. DEMO SCENARIO: Ward 12 Water Supply
        # Baseline 30-day window: [now - 60d, now - 31d] -> EXACTLY 100 complaints
        w12 = ward_by_code["W-12"]
        for i in range(100):
            title, desc = WARD12_WATER_BASELINE_VARIANTS[i % len(WARD12_WATER_BASELINE_VARIANTS)]
            dt = now - timedelta(days=rng.randint(31, 60), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            st = rng.choices(["Resolved", "Verified Closed", "Reopened"], weights=[0.45, 0.35, 0.20])[0]
            complaints_to_insert.append(
                make_complaint(
                    title=title,
                    desc=desc,
                    cat="Water Supply",
                    ward=w12,
                    created_at=dt,
                    priority=rng.choice(["Critical", "High"]),
                    severity=rng.choice([4, 5]),
                    status=st,
                    is_anon=(i % 7 == 0),
                    citizen_obj=citizen_user if i % 2 == 0 else citizen_user2,
                    reopened_cnt=1 if st == "Reopened" else 0,
                    conf_cnt=rng.randint(2, 14),
                )
            )

        # Post-intervention 30-day window: [now - 30d, now - 1h] -> EXACTLY 40 complaints (60% observed reduction)
        for i in range(40):
            title, desc = WARD12_WATER_POST_VARIANTS[i % len(WARD12_WATER_POST_VARIANTS)]
            dt = now - timedelta(days=rng.randint(1, 29), hours=rng.randint(0, 23))
            st = rng.choices(["Verified Closed", "Resolved", "Assigned", "In Progress"], weights=[0.5, 0.3, 0.1, 0.1])[0]
            complaints_to_insert.append(
                make_complaint(
                    title=title,
                    desc=desc,
                    cat="Water Supply",
                    ward=w12,
                    created_at=dt,
                    priority=rng.choice(["Medium", "Low", "High"]),
                    severity=rng.choice([2, 3]),
                    status=st,
                    citizen_obj=citizen_user if i % 3 == 0 else citizen_user2,
                    conf_cnt=rng.randint(0, 4),
                )
            )

        # B. Active High-Risk Clusters in other wards (for Diagnosis & Live Approval Demo)
        # Ward 7 Sanitation & Drainage (70 complaints)
        w7 = ward_by_code["W-07"]
        for i in range(70):
            title, desc, pri, sev = CATEGORY_TEMPLATES["Sanitation & Drainage"][i % 4]
            dt = now - timedelta(days=rng.randint(0, 24), hours=rng.randint(0, 23))
            st = rng.choices(["Submitted", "Assigned", "In Progress", "Escalated", "Resolved"], weights=[0.2, 0.25, 0.25, 0.15, 0.15])[0]
            complaints_to_insert.append(
                make_complaint(title, desc, "Sanitation & Drainage", w7, dt, pri, sev, st, conf_cnt=rng.randint(3, 18))
            )

        # Ward 4 Roads & Potholes (60 complaints)
        w4 = ward_by_code["W-04"]
        for i in range(60):
            title, desc, pri, sev = CATEGORY_TEMPLATES["Roads & Potholes"][i % 4]
            dt = now - timedelta(days=rng.randint(0, 28), hours=rng.randint(0, 23))
            st = rng.choices(["Assigned", "In Progress", "Escalated", "Resolved"], weights=[0.3, 0.25, 0.2, 0.25])[0]
            complaints_to_insert.append(
                make_complaint(title, desc, "Roads & Potholes", w4, dt, pri, sev, st, conf_cnt=rng.randint(2, 12))
            )

        # Ward 9 Electricity & Streetlights (50 complaints)
        w9 = ward_by_code["W-09"]
        for i in range(50):
            title, desc, pri, sev = CATEGORY_TEMPLATES["Electricity & Streetlights"][i % 4]
            dt = now - timedelta(days=rng.randint(0, 25), hours=rng.randint(0, 23))
            st = rng.choices(["Assigned", "In Progress", "Resolved", "Verified Closed"], weights=[0.25, 0.25, 0.3, 0.2])[0]
            complaints_to_insert.append(
                make_complaint(title, desc, "Electricity & Streetlights", w9, dt, pri, sev, st, conf_cnt=rng.randint(1, 9))
            )

        # Ward 11 Sanitation Pre/Post partial comparison (40 baseline -> 20 post = 50% observed reduction)
        w11 = ward_by_code["W-11"]
        for i in range(40):
            title, desc, pri, sev = CATEGORY_TEMPLATES["Sanitation & Drainage"][i % 4]
            dt = now - timedelta(days=rng.randint(31, 59), hours=rng.randint(0, 23))
            complaints_to_insert.append(make_complaint(title, desc, "Sanitation & Drainage", w11, dt, pri, sev, "Verified Closed"))
        for i in range(20):
            title, desc, pri, sev = CATEGORY_TEMPLATES["Sanitation & Drainage"][i % 4]
            dt = now - timedelta(days=rng.randint(1, 29), hours=rng.randint(0, 23))
            complaints_to_insert.append(make_complaint(title, desc, "Sanitation & Drainage", w11, dt, pri, sev, "Resolved"))

        # C. Distributed complaints across all wards & categories (~270 more -> ~650 total)
        categories = list(CATEGORY_TEMPLATES.keys())
        for i in range(270):
            cat = rng.choice(categories)
            ward = rng.choice(wards)
            title, desc, pri, sev = rng.choice(CATEGORY_TEMPLATES[cat])
            dt = now - timedelta(days=rng.randint(0, 58), hours=rng.randint(0, 23))
            st = rng.choices(
                ["Submitted", "Assigned", "In Progress", "Resolved", "Verified Closed", "Escalated", "Reopened"],
                weights=[0.12, 0.18, 0.18, 0.22, 0.18, 0.08, 0.04],
            )[0]
            anomaly = i in {12, 47, 133}
            anomaly_msg = (
                "Near-identical burst phrasing detected within 15 minutes — flagged for neutral human verification."
                if anomaly
                else None
            )
            complaints_to_insert.append(
                make_complaint(
                    title=title,
                    desc=desc,
                    cat=cat,
                    ward=ward,
                    created_at=dt,
                    priority=pri,
                    severity=sev,
                    status=st,
                    is_anon=(i % 9 == 0),
                    conf_cnt=rng.randint(0, 7),
                    anomaly=anomaly,
                    anomaly_msg=anomaly_msg,
                )
            )

        # Compute real SentenceTransformer embeddings in batches
        texts = [f"{c.title}. {c.description}" for c in complaints_to_insert]
        print(f"Encoding {len(texts)} synthetic CPGRAMS complaints with SentenceTransformer...")
        embeddings = encode_texts(texts)
        for comp, emb in zip(complaints_to_insert, embeddings):
            comp.embedding_json = emb

        # Train Scikit-learn classifier on this richer dataset
        classifier_service.train(
            texts,
            [c.category for c in complaints_to_insert],
            [c.ai_priority for c in complaints_to_insert],
            save=True,
        )

        db.add_all(complaints_to_insert)
        db.flush()

        # 4. Run real Root-Cause Clustering & Recurrence Prediction on DB records
        ward_name_map = {w.id: w.name for w in wards}
        records_for_cluster = [
            {
                "id": c.id,
                "tracking_code": c.tracking_code,
                "title": c.title,
                "description": c.description,
                "category": c.category,
                "ward_id": c.ward_id,
                "ward_name": ward_name_map[c.ward_id],
                "department_id": c.department_id,
                "severity": c.severity,
                "embedding_json": c.embedding_json,
                "sla_breached": c.sla_breached,
                "reopened_count": c.reopened_count,
                "community_confirmations_count": c.community_confirmations_count,
                "created_at": c.created_at,
            }
            for c in complaints_to_insert
        ]
        discovered = discover_clusters_from_complaints(records_for_cluster, min_cluster_size=8)

        clusters_created = []
        comp_by_id = {c.id: c for c in complaints_to_insert}
        cutoff_30 = now - timedelta(days=30)
        cutoff_7 = now - timedelta(days=7)

        for idx, cl_data in enumerate(discovered, start=1):
            member_recs = [comp_by_id[cid] for cid in cl_data["complaint_ids"]]
            c30 = sum(1 for m in member_recs if m.created_at >= cutoff_30)
            c7 = sum(1 for m in member_recs if m.created_at >= cutoff_7)
            breach_ratio = sum(1 for m in member_recs if m.sla_breached) / max(1, len(member_recs))
            reopen_ratio = sum(1 for m in member_recs if m.reopened_count > 0) / max(1, len(member_recs))
            comm_avg = sum(m.community_confirmations_count for m in member_recs) / max(1, len(member_recs))
            is_w12_water = cl_data["ward_id"] == w12.id and cl_data["category"] == "Water Supply"

            pred = recurrence_predictor.predict_cluster_risk(
                {
                    "complaints_30d": c30 or len(member_recs),
                    "complaints_7d": c7,
                    "avg_severity": cl_data["supporting_evidence"]["avg_severity"],
                    "sla_breach_ratio": breach_ratio,
                    "reopened_ratio": reopen_ratio,
                    "has_completed_prevention": 1 if is_w12_water else 0,
                    "community_confirmations_avg": comm_avg,
                }
            )

            cl = RootCauseCluster(
                cluster_code=f"RC-{idx:03d}",
                title=cl_data["title"],
                category=cl_data["category"],
                ward_id=cl_data["ward_id"],
                department_id=cl_data["department_id"],
                probable_root_cause=cl_data["probable_root_cause"],
                supporting_evidence=cl_data["supporting_evidence"],
                confidence_score=cl_data["confidence_score"],
                complaint_count=cl_data["complaint_count"],
                recurrence_risk_score=pred["recurrence_probability"],
                recurrence_risk_label=pred["risk_label"],
                status="Intervention Completed" if is_w12_water else "Detected",
                is_synthetic=True,
            )
            db.add(cl)
            db.flush()
            clusters_created.append(cl)

            for m in member_recs:
                m.cluster_id = cl.id
                m.is_repeat_cluster_member = True

        # 5. Preventive Actions (including Ward 12 100 -> 40 = 60% Demo Action!)
        w12_cluster = next((c for c in clusters_created if c.ward_id == w12.id and c.category == "Water Supply"), None)
        w7_cluster = next((c for c in clusters_created if c.ward_id == w7.id and c.category == "Sanitation & Drainage"), None)
        w4_cluster = next((c for c in clusters_created if c.ward_id == w4.id and c.category == "Roads & Potholes"), None)
        w11_cluster = next((c for c in clusters_created if c.ward_id == w11.id and c.category == "Sanitation & Drainage"), None)

        intervention_date_w12 = now - timedelta(days=30, hours=12)
        act1 = PreventiveAction(
            action_code="PREV-2026-001",
            cluster_id=w12_cluster.id if w12_cluster else None,
            department_id=depts["Water Supply"].id,
            ward_id=w12.id,
            category="Water Supply",
            title="Replace corroded 300mm main feeder valve & deploy pressure loggers (Ward 12 Sector 4)",
            description="Targeted engineering intervention replacing leaking Sector 4 trunk gate valve and sealing adjacent joints identified from 100 clustered water-supply complaints.",
            action_type="Infrastructure Replacement",
            estimated_cost_inr=680000,
            status="Completed",
            proposed_by_id=water_officer.id,
            approved_by_id=admin_user.id,
            approved_at=now - timedelta(days=34),
            completed_at=intervention_date_w12,
            baseline_start=now - timedelta(days=60),
            baseline_end=now - timedelta(days=31),
            post_start=now - timedelta(days=30),
            post_end=now,
            baseline_repeat_count=100,
            post_repeat_count=40,
            observed_reduction_pct=60.0,
            is_synthetic=True,
        )

        act2 = PreventiveAction(
            action_code="PREV-2026-002",
            cluster_id=w11_cluster.id if w11_cluster else None,
            department_id=depts["Sanitation & Drainage"].id,
            ward_id=w11.id,
            category="Sanitation & Drainage",
            title="Mechanized desilting & steel mesh installation in Shahdara storm drains",
            description="Preventive desilting of primary market drain channels and installation of plastic-trap grates.",
            action_type="Preventive Desilting",
            estimated_cost_inr=420000,
            status="Completed",
            proposed_by_id=sanitation_officer.id,
            approved_by_id=admin_user.id,
            approved_at=now - timedelta(days=33),
            completed_at=now - timedelta(days=30),
            baseline_start=now - timedelta(days=60),
            baseline_end=now - timedelta(days=31),
            post_start=now - timedelta(days=30),
            post_end=now,
            baseline_repeat_count=40,
            post_repeat_count=20,
            observed_reduction_pct=50.0,
            is_synthetic=True,
        )

        act3 = PreventiveAction(
            action_code="PREV-2026-003",
            cluster_id=w7_cluster.id if w7_cluster else None,
            department_id=depts["Sanitation & Drainage"].id,
            ward_id=w7.id,
            category="Sanitation & Drainage",
            title="Emergency Laxmi Nagar Drain Re-profiling & Daily Tipper Route Expansion",
            description="Recommended by AI Root-Cause Engine after 70 clustered sanitation/drainage grievances in Ward 7.",
            action_type="Drain Rehabilitation & Fleet Routing",
            estimated_cost_inr=540000,
            status="Proposed",
            proposed_by_id=sanitation_officer.id,
            is_synthetic=True,
        )

        act4 = PreventiveAction(
            action_code="PREV-2026-004",
            cluster_id=w4_cluster.id if w4_cluster else None,
            department_id=depts["Roads & Potholes"].id,
            ward_id=w4.id,
            category="Roads & Potholes",
            title="Cold-mix sub-base waterproofing & manhole collar leveling (Ward 4)",
            description="Addresses recurring wet-weather asphalt craters along Lajpat Nagar arterial stretch.",
            action_type="Road Sub-base Sealing",
            estimated_cost_inr=790000,
            status="Approved",
            proposed_by_id=roads_officer.id,
            approved_by_id=admin_user.id,
            approved_at=now - timedelta(days=2),
            is_synthetic=True,
        )
        db.add_all([act1, act2, act3, act4])

        # 6. Feedback & Community Confirmations (with real NLTK VADER sentiment)
        resolved_samples = [c for c in complaints_to_insert if c.status in {"Resolved", "Verified Closed"}][:45]
        feedback_texts = [
            (5, "Water pressure is completely restored after the valve repair. Thank you for quick permanent work."),
            (4, "Drain was cleaned well and smell is gone, though follow-up sweeping took an extra day."),
            (2, "Temporary patch only, road potholes started loosening again after rain."),
            (5, "Streetlights are bright and working reliably now."),
            (3, "Complaint resolved within SLA timeline, satisfactory."),
        ]
        for idx, c in enumerate(resolved_samples):
            rating, comment = feedback_texts[idx % len(feedback_texts)]
            sent = analyze_feedback_sentiment(comment, rating)
            db.add(
                ComplaintFeedback(
                    complaint_id=c.id,
                    citizen_id=c.citizen_id,
                    rating=rating,
                    comment=comment,
                    sentiment_label=sent["sentiment_label"],
                    sentiment_score=sent["sentiment_score"],
                )
            )

        # 7. Initial Audit Logs & Notifications
        db.add(
            AuditLog(
                actor_user_id=admin_user.id,
                actor_role="admin",
                action="SYNTHETIC_DATASET_SEEDED",
                entity_type="system",
                entity_id="CPGRAMS-SYNTH-2026",
                details_json={"total_complaints": len(complaints_to_insert), "clusters": len(clusters_created)},
            )
        )
        db.add(
            Notification(
                role_target="admin",
                title="Proposed Preventive Action Ready for Approval",
                message="PREV-2026-003 (Ward 7 Laxmi Nagar Drainage) awaits administrative sign-off.",
                level="warning",
            )
        )
        db.add(
            Notification(
                role_target="department",
                title="Ward 7 Recurring Cluster Alert",
                message="70 clustered Sanitation & Drainage complaints detected in Laxmi Nagar.",
                level="escalation",
            )
        )

        db.commit()
        print(f"Seeded {len(complaints_to_insert)} complaints, {len(clusters_created)} root-cause clusters, 4 preventive actions.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database(force=True)
