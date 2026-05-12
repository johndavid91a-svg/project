# 🛰️ Space Tracker - Pakistan Airspace Surveillance System

A comprehensive satellite tracking and surveillance system for monitoring satellite crossings over Pakistan's airspace, with rocket launch tracking capabilities.

## 📋 Overview

**Space Tracker** is an advanced satellite surveillance system that provides:
- Real-time satellite tracking over Pakistan airspace
- Automated anomaly detection
- Rocket launch monitoring worldwide
- Interactive web-based visualization
- Comprehensive daily reports

## 🚀 Features

### 1. **Satellite Border Surveillance**
- Tracks 60+ satellites crossing Pakistan airspace
- Real-time position calculation using SGP4 propagation
- Automated anomaly detection (long duration, increased frequency)
- Daily comprehensive reports in Word format
- Historical data tracking and analysis

### 2. **Rocket Launch Tracking**
- Monitors upcoming and recent launches worldwide
- Highlights launches from specific countries (India, Pakistan, etc.)
- Detailed launch information and status
- Automated report generation

### 3. **Interactive Web Interface**
- Pakistan Orbit Tracker (React + Vite frontend)
- Real-time satellite visualization
- Multiple satellite categories (ISS, Starlink, Weather, etc.)
- FastAPI backend for TLE data

## 📁 Project Structure

```
Space_Tracker/
├── Satellite_Tracker/          # Satellite surveillance module
│   ├── satellite_tracker_v2.py # Main tracking script
│   ├── documents/              # Generated daily reports
│   ├── satellite_history.json  # Historical crossing data
│   ├── anomalies.json          # Detected anomalies
│   └── *.html                  # Interactive maps
│
├── Rocket_Launches/            # Rocket launch tracking module
│   ├── launch_tracker.py       # Launch monitoring script
│   └── documents/              # Launch reports
│
├── pakistan-orbit-tracker-main/ # Web-based tracker
│   ├── backend/                # FastAPI backend
│   │   └── main.py            # API endpoints
│   ├── src/                    # React frontend
│   └── public/                 # Static assets
│
├── space_tracker_app.py        # Main GUI application
├── generate_15day_report.py    # Report generator
└── Launch Space Tracker.bat    # Windows launcher
```

## 🛠️ Installation

### Prerequisites
- Python 3.8+
- Node.js 16+ (for web interface)
- Git

### Python Dependencies
```bash
cd Satellite_Tracker
pip install -r requirements.txt
```

Key packages:
- `sgp4` - Satellite orbit propagation
- `requests` - API calls
- `python-docx` - Report generation
- `matplotlib` - Visualization
- `fastapi` - Backend API
- `uvicorn` - ASGI server

### Frontend Setup
```bash
cd pakistan-orbit-tracker-main/pakistan-orbit-tracker-main
npm install
```

## 🚀 Usage

### Option 1: GUI Application (Recommended)
```bash
python space_tracker_app.py
```
Or double-click `Launch Space Tracker.bat`

### Option 2: Command Line

**Satellite Tracking:**
```bash
cd Satellite_Tracker
python satellite_tracker_v2.py
```

**Rocket Launch Tracking:**
```bash
cd Rocket_Launches
python launch_tracker.py
```

**Web Interface:**
```bash
# Terminal 1 - Backend
cd pakistan-orbit-tracker-main/pakistan-orbit-tracker-main/backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 - Frontend
cd pakistan-orbit-tracker-main/pakistan-orbit-tracker-main
npm run dev
```

### Generate 15-Day Report
```bash
python generate_15day_report.py
```
Report will be saved to Desktop as `Pakistan_15Day_Surveillance_Report.docx`

## 📊 Data Sources

- **TLE Data**: SatNOGS Database + CelesTrak
- **Satellite Metadata**: SatNOGS API
- **Rocket Launches**: Launch Library 2 API
- **Border Data**: PakData GISData (GeoJSON)

## 🔍 Anomaly Detection

The system automatically detects:
- **Long Duration**: Satellites staying in airspace longer than normal (>50% above average)
- **Increased Frequency**: Satellites crossing more often than usual (>100% increase)

Severity Levels:
- 🔴 **HIGH**: Significant deviation from normal patterns
- 🟡 **MEDIUM**: Moderate deviation requiring monitoring

## 📈 Reports

### Daily Reports Include:
- Total border crossings
- Unique satellites tracked
- Country-wise analysis
- Satellite type breakdown
- Anomaly detection results
- Detailed crossing logs

### 15-Day Comprehensive Report:
- Executive summary
- Daily statistics table
- Country and operator analysis
- Complete anomaly records
- Key findings and insights

## 🌍 Coverage Area

**Pakistan Airspace:**
- Longitude: 60°E to 77°E
- Latitude: 23°N to 37°N

## 🛰️ Tracked Satellites

Categories include:
- Space Stations (ISS, Tiangong)
- Weather Satellites (NOAA, METOP, Fengyun)
- Earth Observation (Landsat, Sentinel, Cartosat)
- Navigation (GPS, GLONASS, Galileo, BeiDou)
- Reconnaissance (Yaogan, Gaofen)
- Communications (Geostationary)

## 📝 License

This project is for educational and research purposes.

## 🤝 Contributing

Contributions are welcome! Please feel free to submit pull requests.

## 📧 Contact

For questions or support, please open an issue on GitHub.

## 🙏 Acknowledgments

- CelesTrak for TLE data
- SatNOGS for satellite database
- Launch Library 2 for launch data
- PakData for GeoJSON border data

---

**Last Updated:** May 2026  
**Version:** 2.0  
**Status:** Active Development
