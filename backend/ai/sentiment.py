import os
from typing import Dict
import nltk

_VADER = None
_VADER_CHECKED = False

POSITIVE_CUES = {
    "good", "great", "resolved", "fast", "quick", "clean", "working", "thank", "thanks",
    "helpful", "fixed", "satisfied", "excellent", "अच्छा", "धन्यवाद", "सही", "तेज", "सुधार",
}
NEGATIVE_CUES = {
    "bad", "poor", "worst", "delayed", "broken", "ignored", "useless", "dirty", "leaking",
    "reopened", "failed", "incomplete", "rude", "slow", "खराब", "बदबू", "गंदा", "अधूरा", "देरी",
}


def _get_vader():
    global _VADER, _VADER_CHECKED
    if _VADER_CHECKED:
        return _VADER
    _VADER_CHECKED = True
    try:
        nltk.data.find("sentiment/vader_lexicon.zip")
        from nltk.sentiment import SentimentIntensityAnalyzer
        _VADER = SentimentIntensityAnalyzer()
        return _VADER
    except LookupError:
        if os.getenv("ALLOW_NLTK_DOWNLOAD", "0") == "1":
            try:
                nltk.download("vader_lexicon", quiet=True)
                from nltk.sentiment import SentimentIntensityAnalyzer
                _VADER = SentimentIntensityAnalyzer()
                return _VADER
            except Exception:
                return None
        return None
    except Exception:
        return None


def analyze_feedback_sentiment(text: str, rating: int = 3) -> Dict[str, object]:
    cleaned = (text or "").strip()
    vader = _get_vader()
    if vader is not None and cleaned:
        scores = vader.polarity_scores(cleaned)
        compound = float(scores["compound"])
    else:
        tokens = set(cleaned.lower().split())
        pos = len(tokens & POSITIVE_CUES)
        neg = len(tokens & NEGATIVE_CUES)
        compound = (pos - neg) / max(1, pos + neg) if (pos + neg) > 0 else 0.0

    # Blend gently with explicit 1-5 star rating if comment is very short / Hindi
    if len(cleaned) < 12 or compound == 0.0:
        rating_norm = (rating - 3) / 2.0  # -1.0 to +1.0
        compound = round(0.4 * compound + 0.6 * rating_norm, 3)

    if compound >= 0.15:
        label = "Positive"
    elif compound <= -0.15:
        label = "Negative"
    else:
        label = "Neutral"

    return {
        "sentiment_label": label,
        "sentiment_score": round(float(compound), 3),
        "analyzer": "NLTK VADER + Rating Context" if vader else "Bilingual Lexicon Fallback",
    }
