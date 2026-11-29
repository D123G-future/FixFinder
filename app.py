import os
import re
import ssl
import html
import json
import base64
import mimetypes
import subprocess
import urllib.parse
import urllib.request
from io import BytesIO
from PIL import Image

import gradio as gr
from google import genai

print("🚀 Starting FixFinder on 0.0.0.0:7860 for Hugging Face Spaces...")

# =====================================================================
# 🔑 1. TIER 1 GEMINI API CONFIGURATION
# =====================================================================
API_KEYS = [
    "AQ.Ab8RN6J3wskab5b0hz5WJNzowSmm8BhqrgMUQgYayX8wRwo5wA",
]

MODELS_TO_TRY = [
    "gemini-3.8-flash",
    "gemini-3.8-flash-lite",
    "gemini-2.5-flash",
]

REPORT_CACHE = {}

DEFAULT_LAT = 34.3917
DEFAULT_LON = -118.5426

BOLD_PASTE_LINE = "👉 [ 𝗽𝗮𝘀𝘁𝗲 𝗶𝗺𝗮𝗴𝗲 𝗵𝗲𝗿𝗲 𝘂𝘀𝗶𝗻𝗴 𝗰𝘁𝗿𝗹+𝘃 ] 👈"
SSL_CTX = ssl._create_unverified_context()

STEP2_LOADING_HTML = """
<div style="margin-top:12px; padding:14px 16px; border-radius:8px; background:var(--background-fill-secondary); border:2px solid #3b82f6; color:var(--body-text-color); display:flex; align-items:center; gap:14px;">
    <svg width="28" height="28" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" style="flex-shrink:0;">
        <circle cx="12" cy="12" r="10" stroke="var(--border-color-primary)" stroke-width="3" fill="none" opacity="0.3"/>
        <path d="M12 2 A10 10 0 0 1 22 12" stroke="#3b82f6" stroke-width="3" stroke-linecap="round" fill="none">
            <animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="0.75s" repeatCount="indefinite"/>
        </path>
    </svg>
    <div>
        <div style="font-size:14.5px; font-weight:bold; margin-bottom:2px;">⏳ Analyzing Hazard Photo with Gemini Vision...</div>
        <div style="font-size:12.5px; opacity:0.9;">
            Inspecting visual evidence, preparing your photo for clipboard paste, and routing to the municipal department. Opening Step 3 automatically...
        </div>
    </div>
</div>
"""

GET_COORDS_JS = """
async (current_val) => {
    return new Promise((resolve) => {
        if (!navigator.geolocation) {
            resolve("34.3917, -118.5426");
            return;
        }
        navigator.geolocation.getCurrentPosition(
            (pos) => {
                const lat = pos.coords.latitude.toFixed(5);
                const lon = pos.coords.longitude.toFixed(5);
                resolve(lat + ", " + lon);
            },
            (err) => {
                resolve("34.3917, -118.5426");
            },
            { enableHighAccuracy: true, timeout: 8000 }
        );
    });
}
"""

OPEN_GMAIL_AND_COPY_JS = """
async (to_email, subject, body, photo) => {
    const boldLine = "👉 [ 𝗽𝗮𝘀𝘁𝗲 𝗶𝗺𝗮𝗴𝗲 𝗵𝗲𝗿𝗲 𝘂𝘀𝗶𝗻𝗴 𝗰𝘁𝗿𝗹+𝘃 ] 👈";
    let finalBody = body || "";
    if (photo && !finalBody.includes("𝗽𝗮𝘀𝘁𝗲 𝗶𝗺𝗮𝗴𝗲")) {
        finalBody = finalBody.trim() + "\\n\\n" + boldLine;
    }

    try {
        const imgEl = document.querySelector('#fixfinder_thumb_img');
        if (imgEl && imgEl.src && navigator.clipboard && window.ClipboardItem) {
            const resp = await fetch(imgEl.src);
            const blob = await resp.blob();
            await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })]);
        }
    } catch (err) {
        console.log("Browser clipboard note:", err);
    }

    const params = new URLSearchParams({
        view: "cm",
        fs: "1",
        to: to_email || "",
        su: subject || "",
        body: finalBody
    });
    const gmailUrl = "https://mail.google.com/mail/?" + params.toString();
    window.open(gmailUrl, "_blank");
    return [to_email, subject, body, photo];
}
"""

GO_TO_STEP_1_JS = "() => { const t = document.querySelectorAll('[role=\"tab\"]'); if (t[0]) t[0].click(); return []; }"
GO_TO_STEP_2_JS = "() => { const t = document.querySelectorAll('[role=\"tab\"]'); if (t[1]) t[1].click(); return []; }"
GO_TO_STEP_3_IF_VALID_JS = """
(dept) => {
    if (dept && !dept.includes("Missing Information")) {
        const t = document.querySelectorAll('[role="tab"]');
        if (t[2]) t[2].click();
    }
    return dept;
}
"""

def ensure_paste_placeholder(body_text, has_photo):
    if not has_photo:
        return body_text
    if "𝗽𝗮𝘀𝘁𝗲 𝗶𝗺𝗮𝗴𝗲" in body_text or "paste image here" in body_text.lower():
        return body_text

    signoff_match = re.search(r"\n\s*(Sincerely|Thank you|Best regards|Respectfully)", body_text, re.IGNORECASE)
    if signoff_match:
        idx = signoff_match.start()
        return body_text[:idx].rstrip() + f"\n\n{BOLD_PASTE_LINE}\n" + body_text[idx:]
    return body_text.rstrip() + f"\n\n{BOLD_PASTE_LINE}"

def resolve_location_coords(loc_str):
    if not loc_str or not loc_str.strip():
        return DEFAULT_LAT, DEFAULT_LON, "Santa Clarita, CA"

    clean = loc_str.strip()

    coord_match = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$", clean)
    if coord_match:
        lat = float(coord_match.group(1))
        lon = float(coord_match.group(2))
        return lat, lon, f"{lat:.5f}, {lon:.5f}"

    search_query = clean if any(w in clean.lower() for w in ["ca", "california", ","]) else f"{clean}, Santa Clarita, CA"

    try:
        arcgis_url = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?" + urllib.parse.urlencode({
            "SingleLine": search_query,
            "location": f"{DEFAULT_LON},{DEFAULT_LAT}",
            "outFields": "Match_addr,PlaceName",
            "maxLocations": 1,
            "f": "json"
        })
        req = urllib.request.Request(arcgis_url, headers={"User-Agent": "FixFinderCivicApp/1.0"})
        with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates", [])
            if candidates:
                best = candidates[0]
                lat = float(best["location"]["y"])
                lon = float(best["location"]["x"])
                place = best.get("attributes", {}).get("PlaceName")
                addr = best.get("address", clean)
                label = f"{place} ({addr})" if place and place.lower() not in addr.lower() else addr
                return lat, lon, f"{label} [{lat:.5f}, {lon:.5f}]"
    except Exception as e:
        print("ArcGIS geocoder note:", e)

    try:
        nom_url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
            "q": search_query,
            "format": "json",
            "limit": 1
        })
        req = urllib.request.Request(nom_url, headers={"User-Agent": "FixFinderCivicApp/1.0"})
        with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data:
                lat = float(data[0]["lat"])
                lon = float(data[0]["lon"])
                label = data[0].get("display_name", clean)
                return lat, lon, f"{label} [{lat:.5f}, {lon:.5f}]"
    except Exception as e:
        print("Nominatim geocoder note:", e)

    return DEFAULT_LAT, DEFAULT_LON, clean

def generate_map_html(loc_str):
    lat, lon, resolved_label = resolve_location_coords(loc_str)
    safe_label = html.escape(resolved_label, quote=True)

    iframe_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  body {{ margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #f8fafc; }}
  #topbar {{
    padding: 8px 12px;
    background: #1e293b;
    border-bottom: 1px solid #334155;
    font-size: 13px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }}
  #map {{ width: 100%; height: 380px; cursor: crosshair; }}
  .badge {{
    background: #2563eb;
    color: white;
    padding: 3px 8px;
    border-radius: 4px;
    font-size: 11.5px;
    font-weight: 600;
  }}
</style>
</head>
<body>
  <div id="topbar">
    <div id="status_text">🛰️ <b>Pinned Location:</b> {safe_label}</div>
    <div class="badge">🖱️ Tap or click anywhere on map to move pin!</div>
  </div>
  <div id="map"></div>

  <script>
    const startLat = {lat};
    const startLon = {lon};

    const satTiles = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
      maxZoom: 19,
      attribution: 'Tiles &copy; Esri'
    }});

    const roadOverlay = L.tileLayer('https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
      maxZoom: 19
    }});
    const placeOverlay = L.tileLayer('https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
      maxZoom: 19
    }});

    const satelliteHybrid = L.layerGroup([satTiles, roadOverlay, placeOverlay]);

    const streetTiles = L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap'
    }});

    const map = L.map('map', {{
      center: [startLat, startLon],
      zoom: 17,
      layers: [satelliteHybrid]
    }});

    L.control.layers({{
      "🛰️ Satellite + Street Names": satelliteHybrid,
      "🗺️ Standard Street Map": streetTiles
    }}).addTo(map);

    const marker = L.marker([startLat, startLon], {{ draggable: true }}).addTo(map);
    marker.bindPopup("<b>📍 Hazard Location</b><br>Tap anywhere on the map or drag this pin!").openPopup();

    function syncToGradioTextbox(newText) {{
      try {{
        const parentDoc = window.parent.document;
        const container = parentDoc.querySelector('#fixfinder_loc_box');
        if (!container) return;
        const inputEl = container.querySelector('textarea, input');
        if (!inputEl) return;

        const proto = inputEl.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
        if (setter) {{
          setter.call(inputEl, newText);
        }} else {{
          inputEl.value = newText;
        }}
        inputEl.dispatchEvent(new Event('input', {{ bubbles: true }}));
        inputEl.dispatchEvent(new Event('change', {{ bubbles: true }}));
      }} catch (err) {{
        console.log("Sync note:", err);
      }}
    }}

    async function handlePinMove(latNum, lonNum) {{
      const latFixed = latNum.toFixed(5);
      const lonFixed = lonNum.toFixed(5);
      const statusEl = document.getElementById('status_text');
      statusEl.innerHTML = `🛰️ <b>Pin Moved:</b> Looking up address at (${{latFixed}}, ${{lonFixed}})...`;

      let finalLabel = `${{latFixed}}, ${{lonFixed}}`;
      try {{
        const revUrl = `https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/reverseGeocode?location=${{lonFixed}},${{latFixed}}&f=pjson`;
        const resp = await fetch(revUrl);
        const data = await resp.json();
        if (data && data.address && data.address.Match_addr) {{
          finalLabel = `${{data.address.Match_addr}} [${{latFixed}}, ${{lonFixed}}]`;
        }}
      }} catch (e) {{}}

      statusEl.innerHTML = `🛰️ <b>Pinned Location:</b> ${{finalLabel}}`;
      marker.setPopupContent(`<b>📍 Hazard Pin Locked</b><br>${{finalLabel}}`).openPopup();
      syncToGradioTextbox(finalLabel);
    }}

    map.on('click', function(e) {{
      marker.setLatLng(e.latlng);
      handlePinMove(e.latlng.lat, e.latlng.lng);
    }});

    marker.on('dragend', function(e) {{
      const pos = marker.getLatLng();
      handlePinMove(pos.lat, pos.lng);
    }});
  </script>
</body>
</html>"""

    escaped_doc = html.escape(iframe_doc, quote=True)
    return f"""
    <div style="border: 1px solid var(--border-color-primary); border-radius: 8px; overflow: hidden; margin-top: 8px;">
        <iframe srcdoc="{escaped_doc}" width="100%" height="418" frameborder="0" scrolling="no"></iframe>
    </div>
    """

def search_and_update_map(loc_str):
    lat, lon, resolved_label = resolve_location_coords(loc_str)
    return resolved_label, generate_map_html(loc_str)

def copy_image_to_windows_clipboard(image_path):
    if os.name != "nt" or not image_path or not os.path.exists(image_path):
        return False
    try:
        temp_png = os.path.abspath("fixfinder_clipboard_temp.png")
        with Image.open(image_path) as im:
            im.convert("RGB").save(temp_png, "PNG")

        safe_path = temp_png.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            f"[System.Windows.Forms.Clipboard]::SetImage([System.Drawing.Image]::FromFile('{safe_path}'))"
        )
        subprocess.run(
            ["powershell", "-Sta", "-NoProfile", "-Command", ps_cmd],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        return True
    except Exception as e:
        print("Clipboard note:", e)
        return False

def get_image_preview_html(image_path):
    if not image_path or not os.path.exists(image_path):
        return ""
    try:
        with Image.open(image_path) as im:
            buf = BytesIO()
            im.convert("RGB").save(buf, format="PNG")
            b64_data = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"""
        <div style="flex-shrink:0;">
            <img id="fixfinder_thumb_img" src="data:image/png;base64,{b64_data}" style="width:95px; height:75px; object-fit:cover; border-radius:6px; border:1px solid var(--border-color-primary);" />
        </div>
        """
    except Exception:
        return ""

def build_unified_clipboard_card(image_path, gmail_opened=False, to_email="", subject="", body=""):
    has_photo = bool(image_path and os.path.exists(image_path))
    thumb_html = get_image_preview_html(image_path) if has_photo else ""

    if to_email or subject or body:
        mailto_url = f"mailto:{urllib.parse.quote(to_email)}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
        mailto_link_html = f"""
        <div style="margin-top:6px; padding-top:6px; border-top:1px solid var(--border-color-primary); font-size:11.5px; line-height:1.35; opacity:0.95;">
            📨 <b>On a Phone or non-Gmail app?</b> <a href="{mailto_url}" style="color:#3b82f6; font-weight:bold; text-decoration:underline;">Tap Here to Open in Your Default Mail App</a> — or copy the <i>To</i>, <i>Subject</i> & <i>Body</i> fields below into <b>Outlook, Yahoo, or Apple Mail</b> and press <code>Ctrl + V</code>!
        </div>
        """
    else:
        mailto_link_html = """
        <div style="margin-top:6px; padding-top:6px; border-top:1px solid var(--border-color-primary); font-size:11.5px; line-height:1.35; opacity:0.95;">
            📨 <b>Not using Gmail?</b> Copy the <i>To</i>, <i>Subject</i> & <i>Body</i> fields below into <b>Outlook, Yahoo, or Apple Mail</b> and press <code>Ctrl + V</code> to paste your photo!
        </div>
        """

    if gmail_opened and has_photo:
        title = "📋 GMAIL OPENED — PASTE PHOTO WITH CTRL + V"
        action_text = "👉 In Gmail, highlight the bold <b>paste image here</b> line and press <code>Ctrl + V</code> (or long-press Paste)!"
    elif gmail_opened and not has_photo:
        return f"""
        <div style="padding:12px 14px; border-radius:8px; background:var(--background-fill-secondary); border:1px solid var(--border-color-primary); color:var(--body-text-color);">
            🌐 <b>Gmail opened in a new browser tab!</b> Your report text is pre-filled and ready to send.
            {mailto_link_html}
        </div>
        """
    elif has_photo:
        title = "📸 PHOTO READY — PASTE INTO GMAIL (CTRL + V)"
        action_text = "👉 Click <b>Open in Gmail</b> below, then press <code>Ctrl + V</code> over the bold reminder line in the email!"
    else:
        return f"""
        <div style="padding:12px 14px; border-radius:8px; background:var(--background-fill-secondary); border:1px solid var(--border-color-primary); color:var(--body-text-color);">
            ✅ <b>Report Ready!</b> Click <b>Open in Gmail</b> below to launch your email.
            {mailto_link_html}
        </div>
        """

    return f"""
    <div style="padding:12px 14px; border-radius:8px; background:var(--background-fill-secondary); border:2px solid #3b82f6; color:var(--body-text-color);">
        <div style="display:flex; gap:12px; align-items:center;">
            {thumb_html}
            <div style="flex:1;">
                <div style="font-size:13.5px; font-weight:bold; margin-bottom:4px;">{title}</div>
                <div style="font-size:12px; line-height:1.35; margin-bottom:6px; opacity:0.92;">
                    Browsers block websites from auto-attaching files across tabs. Your photo is copied to your clipboard:
                </div>
                <div style="padding:6px 10px; border-radius:6px; background:var(--background-fill-primary); border:1px dashed var(--border-color-primary); font-size:12.5px; font-weight:bold;">
                    {action_text}
                </div>
            </div>
        </div>
        {mailto_link_html}
    </div>
    """

def generate_smart_fallback(loc, desc, has_photo):
    text_lower = desc.lower()
    if any(w in text_lower for w in ["tree", "park", "grass", "branch", "trail", "playground"]):
        dept = "City of Santa Clarita Parks, Recreation & Community Services"
        email = "parks@santa-clarita.com"
        subject = f"Park & Trail Maintenance Request - {loc}"
    elif any(w in text_lower for w in ["light", "signal", "sign", "crosswalk", "traffic"]):
        dept = "Santa Clarita Traffic & Transportation Engineering"
        email = "traffic@santa-clarita.com"
        subject = f"Traffic Infrastructure Hazard Report - {loc}"
    elif any(w in text_lower for w in ["trash", "dump", "graffiti", "water", "drain", "flood"]):
        dept = "Santa Clarita Environmental Services & Stormwater Division"
        email = "environment@santa-clarita.com"
        subject = f"Environmental / Stormwater Hazard Report - {loc}"
    else:
        dept = "City of Santa Clarita Public Works Department"
        email = "publicworks@santa-clarita.com"
        subject = f"Public Works Infrastructure Report - {loc}"

    photo_line = f"\n\nI have attached photographic evidence of this hazard for your inspection team's review.\n\n{BOLD_PASTE_LINE}" if has_photo else ""
    body = (
        f"Dear {dept} Team,\n\n"
        f"I am writing to report a community hazard located at or near {loc}.\n\n"
        f"Issue Details: {desc}{photo_line}\n\n"
        f"Could you please dispatch a crew to inspect and address this issue at your earliest convenience? "
        f"Thank you for keeping our neighborhood safe.\n\n"
        f"Sincerely,\nA Concerned Resident"
    )
    return dept, email, subject, body

def call_gemini_with_rotation(prompt, photo_path):
    last_error = None
    for key in API_KEYS:
        if not key:
            continue
        temp_client = genai.Client(api_key=key)
        for model_name in MODELS_TO_TRY:
            try:
                contents = [prompt]
                if photo_path and os.path.exists(photo_path):
                    img = Image.open(photo_path).convert("RGB")
                    contents.append(img)
                response = temp_client.models.generate_content(
                    model=model_name,
                    contents=contents
                )
                return response.text
            except Exception as e:
                last_error = e
                print(f"⚠️ Model ({model_name}) error, trying next... ({e})")
                continue
    raise last_error

def show_step2_loading(issue_description, photo):
    if not issue_description and not photo:
        warn_html = """
        <div style="margin-top:12px; padding:12px 14px; border-radius:8px; background:var(--background-fill-secondary); border:1px solid #ef4444; color:var(--body-text-color);">
            ⚠️ <b>Missing Evidence:</b> Please upload a hazard photo or type a short description above before clicking Analyze.
        </div>
        """
        return warn_html, gr.update(value="⚡ Analyze Photo & Go to Step 3 ➔", interactive=True)

    return (
        STEP2_LOADING_HTML,
        gr.update(value="⏳ Analyzing with Gemini AI... Please wait...", interactive=False)
    )

def process_hazard_report(location, issue_description, photo):
    if not issue_description and not photo:
        warn_html = """
        <div style="margin-top:12px; padding:12px 14px; border-radius:8px; background:var(--background-fill-secondary); border:1px solid #ef4444; color:var(--body-text-color);">
            ⚠️ <b>Missing Evidence:</b> Please upload a hazard photo or type a short description above before clicking Analyze.
        </div>
        """
        return (
            "⚠️ Missing Information",
            "",
            "",
            "",
            gr.update(visible=False),
            "",
            gr.update(selected="step2"),
            warn_html,
            gr.update(value="⚡ Analyze Photo & Go to Step 3 ➔", interactive=True)
        )

    loc = location.strip() if location and location.strip() else "Santa Clarita, CA"
    desc = issue_description.strip() if issue_description else "See attached photo evidence of the hazard."
    has_photo = bool(photo and os.path.exists(photo))

    if has_photo:
        copy_image_to_windows_clipboard(photo)

    cache_key = (loc, desc, photo)
    if cache_key in REPORT_CACHE:
        dept_name, dept_email, subject, body = REPORT_CACHE[cache_key]
        status_card = build_unified_clipboard_card(photo, gmail_opened=False, to_email=dept_email, subject=subject, body=body)
        return (
            dept_name,
            dept_email,
            subject,
            body,
            gr.update(visible=True),
            status_card,
            gr.update(selected="step3"),
            "",
            gr.update(value="⚡ Analyze Photo & Go to Step 3 ➔", interactive=True)
        )

    prompt = f"""
You are a municipal civic routing assistant. A resident has reported an infrastructure or environmental hazard.

Location: {loc}
Resident's Notes: "{desc}"
Photo Evidence Attached: {"Yes (inspect the attached image carefully)" if has_photo else "No"}

Your task:
1. Identify the specific municipal department responsible (e.g., City of Santa Clarita Public Works, Parks & Recreation, Traffic Engineering, Environmental Services). Do NOT include priority or severity labels.
2. Provide the official municipal contact email address.
3. Draft a formal, concise, and respectful report email from the resident to city officials requesting an inspection or repair, incorporating visual details from any provided photo.

Format strictly as:
DEPARTMENT: <Department Name>
EMAIL: <department_email@city.gov>
SUBJECT: <Concise Email Subject>
EMAIL_DRAFT:
<Full body text including location and visual details>
"""

    try:
        raw_text = call_gemini_with_rotation(prompt, photo)

        dept_match = re.search(r"DEPARTMENT:\s*(.*)", raw_text)
        email_match = re.search(r"EMAIL:\s*(.*)", raw_text)
        subject_match = re.search(r"SUBJECT:\s*(.*)", raw_text)
        body_match = re.search(r"EMAIL_DRAFT:\s*([\s\S]*)", raw_text)

        dept_name = dept_match.group(1).strip() if dept_match else "City of Santa Clarita Public Works"
        dept_email = email_match.group(1).strip() if email_match else "publicworks@santa-clarita.com"
        subject = subject_match.group(1).strip() if subject_match else "Civic Hazard Report"
        body = body_match.group(1).strip() if body_match else raw_text

        body = ensure_paste_placeholder(body, has_photo)
        REPORT_CACHE[cache_key] = (dept_name, dept_email, subject, body)
        status_card = build_unified_clipboard_card(photo, gmail_opened=False, to_email=dept_email, subject=subject, body=body)

        return (
            dept_name,
            dept_email,
            subject,
            body,
            gr.update(visible=True),
            status_card,
            gr.update(selected="step3"),
            "",
            gr.update(value="⚡ Analyze Photo & Go to Step 3 ➔", interactive=True)
        )

    except Exception as e:
        print("Activating Fallback:", e)
        dept_name, dept_email, subject, body = generate_smart_fallback(loc, desc, has_photo)
        REPORT_CACHE[cache_key] = (dept_name, dept_email, subject, body)
        status_card = build_unified_clipboard_card(photo, gmail_opened=False, to_email=dept_email, subject=subject, body=body)
        return (
            dept_name,
            dept_email,
            subject,
            body,
            gr.update(visible=True),
            status_card,
            gr.update(selected="step3"),
            "",
            gr.update(value="⚡ Analyze Photo & Go to Step 3 ➔", interactive=True)
        )

def open_gmail_in_browser(to_email, subject, body, photo_path):
    has_photo = bool(photo_path and os.path.exists(photo_path))
    if has_photo:
        copy_image_to_windows_clipboard(photo_path)

    final_body = ensure_paste_placeholder(body, has_photo)
    return build_unified_clipboard_card(photo_path, gmail_opened=True, to_email=to_email, subject=subject, body=final_body)

# =====================================================================
# 🖥️ 2. TABBED STEPPER USER INTERFACE (FIXFINDER)
# =====================================================================
with gr.Blocks(title="FixFinder Civic Hazard Reporter") as demo:
    gr.Markdown("# 🛠️ FixFinder: AI Civic Hazard Reporter")
    gr.Markdown("A 3-step civic utility connecting residents directly to local municipal authorities via satellite geotagging and Gemini Vision.")

    with gr.Tabs(selected="step1") as workflow_tabs:
        with gr.Tab("📍 Step 1: Geotag & Map", id="step1"):
            gr.Markdown("### Step 1: Pin the Hazard on the Satellite Map")
            gr.Markdown(
                "💡 **3 Easy Ways to Pin Your Exact Hazard Location:**\n"
                "1. **🖱️ Tap or Click Directly on the Satellite Map:** Zoom in and tap the exact road, trail, or park spot (or drag the blue pin)—it automatically updates your Location box!\n"
                "2. **🔍 Search Any Street or Place:** Type a landmark or address (e.g., `Bridgeport Park` or `24201 Valencia Blvd`) and press **`Enter`** or click **🔍 Search & Fly to Address**.\n"
                "3. **📍 Auto-GPS:** Click **📍 Use My GPS** to lock onto your current coordinates."
            )
            
            with gr.Row():
                loc_input = gr.Textbox(
                    label="Pinned Hazard Address or Coordinates (Press Enter to Search, or Tap the Satellite Map Below!)",
                    value=f"{DEFAULT_LAT}, {DEFAULT_LON}",
                    placeholder="Type an address or park (e.g., Bridgeport Park) and press Enter...",
                    scale=3,
                    elem_id="fixfinder_loc_box"
                )
                search_map_btn = gr.Button("🔍 Search & Fly to Address", scale=1, variant="secondary")
                gps_btn = gr.Button("📍 Use My GPS", scale=1, variant="secondary")

            map_display = gr.HTML(generate_map_html(f"{DEFAULT_LAT}, {DEFAULT_LON}"))

            with gr.Row():
                to_step2_btn = gr.Button("Next: Upload Evidence (Step 2) ➔", variant="primary")

        with gr.Tab("📸 Step 2: Evidence & Analysis", id="step2"):
            gr.Markdown("### Step 2: Capture Hazard Evidence")
            gr.Markdown("Upload or snap a photo and describe the hazard. Gemini Vision will inspect the photo, draft the report, and take you to Step 3.")

            with gr.Row():
                with gr.Column(scale=1):
                    photo_input = gr.Image(label="Hazard Photo Evidence (Tap to Snap or Upload)", type="filepath")
                with gr.Column(scale=1):
                    issue_input = gr.Textbox(
                        label="Hazard Description",
                        placeholder="E.g., Pothole filled with standing water blocking the bike lane near McBean Parkway.",
                        lines=6
                    )

            with gr.Row():
                back_to_step1_btn = gr.Button("⬅ Back to Step 1 (Location)", variant="secondary", scale=1)
                submit_btn = gr.Button("⚡ Analyze Photo & Go to Step 3 ➔", variant="primary", scale=2)

            step2_loading_status = gr.HTML("")

        with gr.Tab("📬 Step 3: Municipal Review & Dispatch", id="step3"):
            with gr.Row():
                with gr.Column(scale=1):
                    gr.Markdown("### Step 3: Review Official Dispatch")
                    gr.Markdown("Verify the routed department and email draft below, then open your pre-filled report in Gmail.")
                    dept_output = gr.Textbox(label="🏛 Assigned Municipal Department", interactive=False)
                with gr.Column(scale=1):
                    send_status = gr.HTML("")

            with gr.Row():
                to_email_output = gr.Textbox(
                    label="📧 To (Department Email — Editable)",
                    interactive=True,
                    scale=1
                )
                subject_output = gr.Textbox(
                    label="📌 Subject Line",
                    interactive=True,
                    scale=1
                )

            draft_output = gr.Textbox(
                label="📝 Official Email Body (Editable)",
                lines=5,
                interactive=True
            )

            with gr.Row():
                back_to_step2_btn = gr.Button("⬅ Back to Step 2 (Edit Evidence)", variant="secondary", scale=1)
                gmail_web_btn = gr.Button(
                    "🌐 Open in Gmail (Press Ctrl+V to Paste Photo)",
                    variant="primary",
                    visible=False,
                    scale=2
                )

    # --- Event Wiring ---
    gps_btn.click(
        fn=search_and_update_map,
        inputs=[loc_input],
        outputs=[loc_input, map_display],
        js=GET_COORDS_JS
    )

    loc_input.submit(
        fn=search_and_update_map,
        inputs=[loc_input],
        outputs=[loc_input, map_display]
    )

    search_map_btn.click(
        fn=search_and_update_map,
        inputs=[loc_input],
        outputs=[loc_input, map_display]
    )

    to_step2_btn.click(
        fn=lambda: gr.update(selected="step2"),
        inputs=[],
        outputs=[workflow_tabs],
        js=GO_TO_STEP_2_JS
    )

    back_to_step1_btn.click(
        fn=lambda: gr.update(selected="step1"),
        inputs=[],
        outputs=[workflow_tabs],
        js=GO_TO_STEP_1_JS
    )

    submit_btn.click(
        fn=show_step2_loading,
        inputs=[issue_input, photo_input],
        outputs=[step2_loading_status, submit_btn],
        queue=False
    ).then(
        fn=process_hazard_report,
        inputs=[loc_input, issue_input, photo_input],
        outputs=[
            dept_output,
            to_email_output,
            subject_output,
            draft_output,
            gmail_web_btn,
            send_status,
            workflow_tabs,
            step2_loading_status,
            submit_btn
        ]
    ).then(
        fn=lambda d: d,
        inputs=[dept_output],
        outputs=[dept_output],
        js=GO_TO_STEP_3_IF_VALID_JS
    )

    back_to_step2_btn.click(
        fn=lambda: gr.update(selected="step2"),
        inputs=[],
        outputs=[workflow_tabs],
        js=GO_TO_STEP_2_JS
    )

    gmail_web_btn.click(
        fn=open_gmail_in_browser,
        inputs=[to_email_output, subject_output, draft_output, photo_input],
        outputs=[send_status],
        js=OPEN_GMAIL_AND_COPY_JS
    )

if __name__ == "__main__":
    # MUST bind to 0.0.0.0:7860 so Hugging Face's container router never gets Error 503!
    demo.launch(
        server_name="0.0.0.0",
        server_port=int(os.environ.get("GRADIO_SERVER_PORT", 7860)),
        ssr_mode=False
    )