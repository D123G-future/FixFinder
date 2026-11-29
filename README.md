---
title: FixFinder App
emoji: 🐠
colorFrom: pink
colorTo: purple
sdk: gradio
sdk_version: 6.30.0
python_version: '3.13'
app_file: app.py
pinned: false
license: mit
short_description: Connects Residents who see problems to people who fix them.
---
# FixFinder

**Live Demo:** [Try FixFinder on Hugging Face Spaces](https://huggingface.co/spaces/GoDevZilla/FixFinder)

FixFinder is an AI-powered civic hazard reporting web application built for the Congressional App Challenge. It connects residents who spot neighborhood issues (such as potholes, broken streetlights, or graffiti) directly with the local city authorities responsible for fixing them.

## Features
- **AI Hazard Detection:** Uses Google Gemini Vision to analyze uploaded photos and automatically draft accurate issue descriptions.
- **Interactive Satellite Mapping:** Uses Leaflet.js and Esri ArcGIS Geocoding to convert live browser GPS coordinates, map clicks, or typed street addresses into exact map pins.
- **Privacy-First Design:** Requires no user accounts, passwords, or database storage; reports open directly inside the user's own trusted email client.

## How to Run Locally
1. Clone this repository:
   ```bash
   git clone [https://github.com/D123G-future/FixFinder.git](https://github.com/D123G-future/FixFinder.git)
   cd FixFinder
