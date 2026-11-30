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

## Description:
 FixFinder is an AI-powered civic hazard reporting web application built for the Congressional App Challenge. It connects residents who spot neighborhood issues (such as potholes, broken streetlights, or graffiti) directly with the local city authorities responsible for fixing them. People feel disconnected and this app truly gives them a voice to speak up. 

## How to Run Locally
1. Clone this repository:
   ```bash
   git clone [https://github.com/D123G-future/FixFinder.git](https://github.com/D123G-future/FixFinder.git)
   cd FixFinder

## Step by step instructions by UI:
Step 1 has you choose location, either on map, by maunally putting in your location, or if given permission will just grab it from your device.
In step 2, you will describe the problem you see like a broken street light or pothole and put it in. As described above you could also put in a pic that gemini intelligence vision will scan and inderstand. It then gives you assigned department that takes care of that type of issue and makes a email draft you can send from whatever email carrier you use. 

## Features explanation
- **AI Hazard Detection:** Uses Google Gemini Vision to analyze uploaded photos and automatically draft accurate issue descriptions. Has Gemini API key between steps 2 and 3.
- **Interactive Satellite Mapping:** Uses Leaflet.js and Esri ArcGIS Geocoding to convert live browser GPS coordinates, map clicks, or typed street addresses into exact map pins.
- **Privacy-First Design:** Requires no user accounts, passwords, or database storage; reports open directly inside the user's own trusted email client.

## Development process 
See top for languages, Gradio implementation, and testing powershell method. Gemini 4 Argon used. NOTE THAT TEST RUN PICS WERE REMOVED FOR VS CODE FOR THE SAKE OF SIMPLICITY. USE YOUR OWN PICTURES. 

