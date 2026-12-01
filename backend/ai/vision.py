import cv2
import numpy as np
from pathlib import Path


def analyze_uploaded_image(file_path: str) -> dict:
    """
    OpenCV-based visual heuristic inspection for civic grievance photos & resolution evidence.
    Clearly labelled as an OpenCV MVP image inspection simulation/assistant.
    """
    path = Path(file_path)
    if not path.exists():
        return {"analyzed": False, "error": "Image file not found"}

    img = cv2.imread(str(path))
    if img is None:
        return {
            "analyzed": False,
            "is_image": False,
            "note": "Non-image attachment (e.g., PDF/text document) stored securely.",
        }

    height, width = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Sharpness via Laplacian variance
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))

    # Edge / contour density via Canny
    edges = cv2.Canny(gray, 70, 170)
    edge_density = float(np.count_nonzero(edges)) / float(edges.size)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    significant_contours = sum(1 for c in contours if cv2.contourArea(c) > 80)

    # Color channel cues (BGR)
    mean_b, mean_g, mean_r = [float(x) for x in cv2.mean(img)[:3]]

    visual_cues = []
    inferred_visual_issue = "General Civic Infrastructure Scene"

    if mean_b > mean_r + 12 and brightness > 75:
        visual_cues.append("High blue-reflectance signature (possible water pooling/leakage)")
        inferred_visual_issue = "Possible Water Leakage / Standing Water"
    if mean_r > mean_b + 15 and mean_g > mean_b + 8 and brightness < 145:
        visual_cues.append("Brown/turbid earth tones detected (possible muddy water, silt, or unpaved damage)")
        inferred_visual_issue = "Possible Turbid Water / Silt / Road Damage"
    if brightness < 65:
        visual_cues.append("Low ambient illumination (nighttime / streetlight outage context)")
        if inferred_visual_issue == "General Civic Infrastructure Scene":
            inferred_visual_issue = "Low-Light / Possible Streetlight Outage"
    if edge_density > 0.085 and significant_contours >= 12:
        visual_cues.append("High texture & contour fragmentation (possible debris, garbage pile, or cracked surface)")
        if inferred_visual_issue == "General Civic Infrastructure Scene":
            inferred_visual_issue = "Possible Surface Damage / Solid Waste Accumulation"

    if lap_var < 35.0:
        quality_flag = "Blurry / Low Sharpness"
    elif brightness < 40.0:
        quality_flag = "Underexposed / Dark"
    else:
        quality_flag = "Clear Evidence Quality"

    return {
        "analyzed": True,
        "is_image": True,
        "simulation_badge": "OpenCV Visual Heuristic Inspector (MVP)",
        "resolution": f"{width}x{height}",
        "sharpness_laplacian": round(lap_var, 2),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "edge_density": round(edge_density, 4),
        "significant_contours": significant_contours,
        "quality_flag": quality_flag,
        "inferred_visual_issue": inferred_visual_issue,
        "visual_cues": visual_cues or ["Standard structural scene captured"],
    }
