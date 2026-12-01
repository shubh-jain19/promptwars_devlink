import json
import re
from pathlib import Path
from typing import List
from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from config import Config

try:
    import spacy
    try:
        _SPACY_NLP = spacy.load("en_core_web_sm")
    except Exception:
        _SPACY_NLP = spacy.blank("en")
except Exception:
    _SPACY_NLP = None

_STEMMER = PorterStemmer()

CATEGORIES = [
    "Water Supply",
    "Sanitation & Drainage",
    "Roads & Potholes",
    "Electricity & Streetlights",
    "Public Health",
    "Transport & Traffic",
    "Revenue & Civic Docs",
    "Environment & Noise",
]

# Bilingual English + Hindi/Devanagari/Hinglish domain cues for zero-shot / low-resource fallback & keyword extraction
DOMAIN_KEYWORDS = {
    "Water Supply": [
        "water", "pipe", "pipeline", "leak", "leakage", "tap", "supply", "pressure",
        "contaminated", "dirty water", "tanker", "valve", "drinking", "jal", "pani",
        "पाइप", "पानी", "जल", "लीकेज", "नल", "दूषित", "पेयजल",
    ],
    "Sanitation & Drainage": [
        "drain", "sewer", "sewage", "garbage", "waste", "sanitation", "overflow",
        "clog", "blockage", "nala", "dustbin", "toilet", "stink", "कचरा", "नाली",
        "सीवर", "सफाई", "गंदगी", "बदबू",
    ],
    "Roads & Potholes": [
        "road", "pothole", "asphalt", "pavement", "bridge", "footpath", "crater",
        "damaged road", "highway", "street", "manhole", "सड़क", "गड्ढा", "गड्ढे",
        "मरम्मत", "फुटपाथ",
    ],
    "Electricity & Streetlights": [
        "electricity", "power", "outage", "blackout", "transformer", "streetlight",
        "pole", "wire", "voltage", "meter", "spark", "बिजली", "ट्रांसफार्मर",
        "लाइट", "स्ट्रीटलाइट", "करंट", "अंधेरा",
    ],
    "Public Health": [
        "hospital", "clinic", "mosquito", "dengue", "malaria", "fogging", "medicine",
        "doctor", "health", "fever", "अस्पताल", "मच्छर", "डेंगू", "दवा", "स्वास्थ्य",
    ],
    "Transport & Traffic": [
        "traffic", "signal", "bus", "auto", "jam", "parking", "crossing", "zebra",
        "encroachment", "ट्रैफिक", "सिग्नल", "बस", "जाम", "यातायात",
    ],
    "Revenue & Civic Docs": [
        "certificate", "birth", "death", "tax", "property", "mutation", "ration",
        "license", "document", "pension", "प्रमाणपत्र", "कर", "संपत्ति", "पेंशन",
    ],
    "Environment & Noise": [
        "noise", "pollution", "smoke", "tree", "dust", "loudspeaker", "air",
        "burning", "प्रदूषण", "शोर", "धुआं", "पेड़", "धूल",
    ],
}

URGENCY_WORDS = {
    "critical": [
        "emergency", "burst", "flooding", "electrocution", "sparking", "collapse",
        "sewage overflow", "hospital", "contaminated", "dengue", "no water", "days",
        "broken wire", "accident", "आपातकाल", "करंट", "गंभीर", "तुरंत", "खतरा",
    ],
    "high": [
        "urgent", "leakage", "pothole", "outage", "blocked", "stinking", "broken",
        "dark", "children", "school", "elderly", "repeat", "again", "तीसरी बार", "परेशान",
    ],
}

# Seed training corpus so classifier works before/independently of DB seeding too
BASE_TRAINING_CORPUS = [
    ("Main water supply pipeline leaking heavily near Sector 4 valve zero pressure", "Water Supply", "Critical"),
    ("Dirty muddy tap water coming in morning supply contaminated drinking water", "Water Supply", "High"),
    ("No municipal water supply for 4 days in Jal Vihar lane tanker needed", "Water Supply", "Critical"),
    ("Low water pressure on upper floors due to feeder pipe leakage", "Water Supply", "Medium"),
    ("पानी की पाइपलाइन फटी है और सड़क पर पानी बह रहा है", "Water Supply", "Critical"),
    ("Open storm drain overflowing with sewage near vegetable market", "Sanitation & Drainage", "Critical"),
    ("Garbage collection van has not visited for five days overflowing bins", "Sanitation & Drainage", "High"),
    ("Choked sewer manhole causing foul smell in residential block", "Sanitation & Drainage", "High"),
    ("नाली जाम है और गंदा पानी घरों के बाहर जमा हो रहा है", "Sanitation & Drainage", "High"),
    ("Deep dangerous potholes on main arterial road causing two wheeler accidents", "Roads & Potholes", "Critical"),
    ("Road surface washed away after rain open manhole without cover", "Roads & Potholes", "Critical"),
    ("Broken footpath tiles and uneven pavement near bus stand", "Roads & Potholes", "Medium"),
    ("मुख्य सड़क पर बड़े गड्ढे हैं और रात में दुर्घटना का खतरा है", "Roads & Potholes", "High"),
    ("Streetlights not working for two weeks entire stretch completely dark", "Electricity & Streetlights", "High"),
    ("Sparking overhead power cable near transformer pole fire hazard", "Electricity & Streetlights", "Critical"),
    ("Frequent voltage fluctuation and unscheduled power outage at night", "Electricity & Streetlights", "High"),
    ("स्ट्रीटलाइट बंद होने से गली में अंधेरा रहता है", "Electricity & Streetlights", "Medium"),
    ("Stagnant water breeding mosquitoes dengue cases rising no fogging done", "Public Health", "Critical"),
    ("Primary health clinic lacks essential fever medicines and doctor", "Public Health", "High"),
    ("मच्छरों का प्रकोप बढ़ रहा है फॉगिंग करवाने की जरूरत है", "Public Health", "High"),
    ("Traffic signal dead at main junction causing severe gridlock", "Transport & Traffic", "High"),
    ("Illegal parking encroaching bus lane near metro feeder stop", "Transport & Traffic", "Medium"),
    ("Property tax assessment discrepancy and mutation certificate delayed", "Revenue & Civic Docs", "Medium"),
    ("Birth certificate correction pending for 40 days at civic center", "Revenue & Civic Docs", "Low"),
    ("Illegal waste burning causing thick toxic smoke at night", "Environment & Noise", "High"),
    ("High decibel construction noise past midnight near residential colony", "Environment & Noise", "Medium"),
]


def _preprocess_text(text: str) -> str:
    text = (text or "").lower()
    # Keep Devanagari + ASCII alphanumeric tokens
    tokens = re.findall(r"[\w\u0900-\u097F]+", text)
    processed = []
    for tok in tokens:
        if len(tok) <= 1:
            continue
        if re.match(r"^[a-z]+$", tok):
            processed.append(_STEMMER.stem(tok))
        else:
            processed.append(tok)
    return " ".join(processed)


def extract_nlp_keywords(text: str, max_keywords: int = 6) -> List[str]:
    keywords = []
    if _SPACY_NLP is not None:
        doc = _SPACY_NLP(text or "")
        for ent in getattr(doc, "ents", []):
            if ent.text.strip() and ent.text.strip() not in keywords:
                keywords.append(ent.text.strip())
        for tok in doc:
            if tok.pos_ in {"NOUN", "PROPN", "ADJ"} and not tok.is_stop and len(tok.text) > 2:
                w = tok.text.lower()
                if w not in keywords:
                    keywords.append(w)
    if len(keywords) < max_keywords:
        lower = (text or "").lower()
        for cat_words in DOMAIN_KEYWORDS.values():
            for kw in cat_words:
                if kw in lower and kw not in keywords:
                    keywords.append(kw)
                    if len(keywords) >= max_keywords:
                        break
            if len(keywords) >= max_keywords:
                break
    return keywords[:max_keywords]


class GrievanceClassifier:
    """TF-IDF + LogisticRegression classifier persisted safely via JSON corpus cache."""

    def __init__(self):
        self.cache_dir = Path(Config.AI_CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.corpus_path = self.cache_dir / "classifier_corpus.json"
        self.cat_pipeline: Pipeline | None = None
        self.pri_pipeline: Pipeline | None = None
        self._load_or_init()

    def _load_or_init(self):
        if self.corpus_path.exists():
            try:
                data = json.loads(self.corpus_path.read_text(encoding="utf-8"))
                texts = data["texts"]
                cats = data["categories"]
                pris = data["priorities"]
                if texts and len(texts) == len(cats) == len(pris):
                    self.train(texts, cats, pris, save=False)
                    return
            except Exception:
                pass
        texts = [t for t, _, _ in BASE_TRAINING_CORPUS]
        cats = [c for _, c, _ in BASE_TRAINING_CORPUS]
        pris = [p for _, _, p in BASE_TRAINING_CORPUS]
        self.train(texts, cats, pris, save=True)

    def train(self, texts: List[str], categories: List[str], priorities: List[str], save: bool = True):
        proc = [_preprocess_text(t) for t in texts]
        self.cat_pipeline = Pipeline(
            [
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=6000, sublinear_tf=True)),
                ("clf", LogisticRegression(max_iter=1000, C=2.5)),
            ]
        )
        self.cat_pipeline.fit(proc, categories)

        self.pri_pipeline = Pipeline(
            [
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=4000, sublinear_tf=True)),
                ("clf", LogisticRegression(max_iter=1000, C=1.8)),
            ]
        )
        self.pri_pipeline.fit(proc, priorities)

        if save:
            payload = {"texts": list(texts), "categories": list(categories), "priorities": list(priorities)}
            self.corpus_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def predict(self, title: str, description: str) -> dict:
        full_text = f"{title or ''} {description or ''}".strip()
        proc = _preprocess_text(full_text)
        lower = full_text.lower()

        # ML probabilities
        cat_probs = self.cat_pipeline.predict_proba([proc])[0]
        cat_classes = list(self.cat_pipeline.classes_)
        scores = {c: float(p) for c, p in zip(cat_classes, cat_probs)}

        # Bilingual domain keyword boost for Hinglish / Devanagari accuracy
        for cat, words in DOMAIN_KEYWORDS.items():
            hits = sum(1 for w in words if w in lower)
            if hits > 0 and cat in scores:
                scores[cat] += min(0.35, hits * 0.12)

        total = sum(scores.values()) or 1.0
        best_cat = max(scores, key=scores.get)
        cat_conf = round(min(0.99, scores[best_cat] / total), 3)

        # Priority prediction
        pri_probs = self.pri_pipeline.predict_proba([proc])[0]
        pri_classes = list(self.pri_pipeline.classes_)
        pri_map = {c: float(p) for c, p in zip(pri_classes, pri_probs)}

        if any(w in lower for w in URGENCY_WORDS["critical"]):
            pri_map["Critical"] = pri_map.get("Critical", 0.0) + 0.45
        elif any(w in lower for w in URGENCY_WORDS["high"]):
            pri_map["High"] = pri_map.get("High", 0.0) + 0.30

        best_pri = max(pri_map, key=pri_map.get)
        pri_weight = {"Critical": 0.95, "High": 0.78, "Medium": 0.52, "Low": 0.28}.get(best_pri, 0.5)

        return {
            "category": best_cat,
            "category_confidence": cat_conf,
            "priority": best_pri,
            "priority_score": round(pri_weight, 3),
            "keywords": extract_nlp_keywords(full_text),
            "model": "Scikit-learn TF-IDF+LogReg + spaCy/NLTK",
        }


classifier_service = GrievanceClassifier()
