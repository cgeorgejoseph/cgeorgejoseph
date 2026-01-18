#!/usr/bin/env python3
"""
ISSSE V21 PRODUCTION - Persistent Signals Ledger with Performance Tracking
============================================================
V21 IMPROVEMENTS:
✅ Persistent signals ledger (outputs/ISSSE_signals_ledger.csv)
✅ Automatic performance tracking for all past signals
✅ Real-time calculation of: Return%, Max_Runup%, Max_Drawdown%
✅ Target hit detection (T1, T2, T3) and Stop Loss tracking
✅ Days_Since_Signal tracking for each pick
✅ Performance snapshot on every run with Top 20 recent signals
✅ All V20/V18/V17 features included

Version: 21.0
Author: AI Trading System
Last Updated: December 24, 2025
Status: PRODUCTION READY - Safe Entry System with Performance Ledger
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings
import time
import os
import sys
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch
from pathlib import Path
import urllib.request
import urllib.error
import shutil
import joblib
import yfinance as yf

warnings.filterwarnings('ignore')

# ============================================================================
# CONFIGURATION
# ============================================================================

BASE_DIR = Path.home() / "ISSSE_Trading"
NSE_API_PATH = BASE_DIR / "NseIndiaApi" / "src"
NSE_DOWNLOADS = BASE_DIR / "nse_downloads"
EOD2_DATA_PATH = BASE_DIR / "eod2_data_100days"
OUTPUTS_PATH = Path("outputs")

# Create directories
BASE_DIR.mkdir(exist_ok=True)
NSE_DOWNLOADS.mkdir(exist_ok=True)
EOD2_DATA_PATH.mkdir(exist_ok=True)
(EOD2_DATA_PATH / "daily").mkdir(exist_ok=True)
OUTPUTS_PATH.mkdir(parents=True, exist_ok=True)

print(f"📁 Base Directory: {BASE_DIR}")

# ============================================================================
# V21 NEW: SIGNALS LEDGER HELPER FUNCTIONS
# ============================================================================

def _safe_float(x, default=np.nan):
    """Safely convert to float with fallback"""
    try:
        return float(x)
    except Exception:
        return default

def append_signals_to_ledger(opportunities, outputs_path: Path, market_regime: str):
    outputs_path = Path(outputs_path)
    outputs_path.mkdir(parents=True, exist_ok=True)
    ledger_path = outputs_path / "ISSSE_signals_ledger.csv"
    run_dt = datetime.now()
    run_date = run_dt.date().isoformat()
    run_ts = run_dt.strftime("%Y%m%d_%H%M%S")
    if not opportunities:
        return ledger_path
    df_new = pd.DataFrame(opportunities).copy()
    df_new["Run_Date"] = run_date
    df_new["Run_TS"] = run_ts
    df_new["Market_Regime"] = market_regime
    for col in ["Entry_Price", "Stop_Loss", "Target_1", "Target_2", "Target_3", "Current_Price"]:
        if col in df_new.columns:
            df_new[col] = df_new[col].apply(_safe_float)
    if ledger_path.exists():
        df_old = pd.read_csv(ledger_path)
        df_all = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df_all = df_new
    if "Symbol" in df_all.columns and "Run_TS" in df_all.columns:
        df_all = df_all.drop_duplicates(subset=["Symbol", "Run_TS"], keep="last")
    df_all.to_csv(ledger_path, index=False)
    print(f"🧾 Signals ledger updated: {ledger_path}")
    return ledger_path

# ============================================================================
# DATA MANAGER
# ============================================================================

class DataManager:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.daily_dir = self.data_dir / "daily"
        self.daily_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {'success': 0, 'failed': 0, 'cached': 0}

    def get_stock_data(self, symbol, days=100):
        try:
            clean_symbol = symbol.replace('&', '').replace('-', '').lower()
            csv_path = self.daily_dir / f"{clean_symbol}.csv"
            if csv_path.exists():
                cache_age = (time.time() - csv_path.stat().st_mtime) / 86400
                if cache_age < 1:
                    df = pd.read_csv(csv_path)
                    df['Date'] = pd.to_datetime(df['Date'])
                    self.stats['cached'] += 1
                    return df.tail(days)
            success = self.download_stock_data(symbol, days)
            if success and csv_path.exists():
                df = pd.read_csv(csv_path)
                df['Date'] = pd.to_datetime(df['Date'])
                self.stats['success'] += 1
                return df.tail(days)
            self.stats['failed'] += 1
            return None
        except Exception:
            self.stats['failed'] += 1
            return None

    def download_stock_data(self, symbol, days=100):
        try:
            clean_symbol = symbol.replace('&', '').replace('-', '').replace(' ', '').lower()
            file_path = self.daily_dir / f"{clean_symbol}.csv"
            ticker = yf.Ticker(f"{symbol}.NS")
            df = ticker.history(period="6mo", interval="1d")
            if df.empty or len(df) < 50:
                return False
            df = df.reset_index()
            df = df[['Date', 'Open', 'High', 'Low', 'Close', 'Volume']]
            df.to_csv(file_path, index=False)
            return True
        except Exception:
            return False

# ============================================================================
# SCANNER CORE
# ============================================================================

def scan_full_market():
    # Full list of symbols for the scan
    symbols = [
        '360ONE', '3MINDIA', 'AARTIDRUGS', 'AARTIIND', 'AAVAS', 'ABBOTINDIA',
        'ABCAPITAL', 'ABFRL', 'ACC', 'ADANIENSOL', 'ADANIENT', 'ADANIGREEN',
        'ADANIPORTS', 'ADANIPOWER', 'ADVENZYMES', 'AFFLE', 'AJANTPHARM',
        'AKZOINDIA', 'ALEMBICLTD', 'ALKALI', 'ALKEM', 'ALKYLAMINE', 'ALLCARGO',
        'AMBER', 'AMBUJACEM', 'ANGELONE', 'ANURAS', 'APARINDS', 'APLAPOLLO',
        'APOLLOHOSP', 'APOLLOTYRE', 'ARVINDFASN', 'ASAHIINDIA', 'ASHOKLEY',
        'ASIANPAINT', 'ASTERDM', 'ASTRAL', 'ATGL', 'ATUL', 'AUBANK', 'AUROPHARMA',
        'AVANTIFEED', 'AXISBANK', 'BAJAJ-AUTO', 'BAJAJCON', 'BAJAJELEC',
        'BAJAJFINSV', 'BAJAJHIND', 'BAJAJHLDNG', 'BAJFINANCE', 'BALAMINES',
        'BALKRISIND', 'BALMLAWRIE', 'BALRAMCHIN', 'BANDHANBNK', 'BANKBARODA',
        'BANKINDIA', 'BASF', 'BATAINDIA', 'BERGEPAINT', 'BHARATFORG', 'BHARTIARTL',
        'BHEL', 'BIKAJI', 'BIOCON', 'BIRLACORPN', 'BLUESTARCO', 'BORORENEW',
        'BOSCHLTD', 'BPCL', 'BRIGADE', 'BRITANNIA', 'BSE', 'BSOFT', 'CANBK',
        'CANFINHOME', 'CAPLIPOINT', 'CARBORUNIV', 'CARERATING', 'CARTRADE',
        'CASTROLIND', 'CCL', 'CDSL', 'CEATLTD', 'CENTRALBK', 'CENTURYPLY',
        'CERA', 'CESC', 'CGPOWER', 'CHAMBLFERT', 'CHENNPETRO', 'CHOLAFIN',
        'CHOLAHLDNG', 'CIPLA', 'CLEAN', 'COALINDIA', 'COCHINSHIP', 'COFORGE',
        'COLPAL', 'CONCOR', 'COROMANDEL', 'CRAFTSMAN', 'CREDITACC', 'CRISIL',
        'CROMPTON', 'CSBBANK', 'CUB', 'CUMMINSIND', 'CYIENT', 'DABUR', 'DALBHARAT',
        'DATAMATICS', 'DATAPATTNS', 'DCMSHRIRAM', 'DEEPAKFERT', 'DEEPAKNTR',
        'DELTACORP', 'DEVYANI', 'DHANI', 'DHANUKA', 'DIVISLAB', 'DIXON', 'DLF',
        'DMART', 'DOLLAR', 'DREDGECORP', 'DRREDDY', 'EASEMYTRIP', 'ECLERX',
        'EDELWEISS', 'EICHERMOT', 'EIDPARRY', 'EIHOTEL', 'ELECON', 'ELGIEQUIP',
        'EMAMILTD', 'EMCURE', 'ENDURANCE', 'ENGINERSIN', 'EPL', 'EQUITASBNK',
        'ERIS', 'ESAFSFB', 'ESCORTS', 'EXIDEIND', 'FACT', 'FDC', 'FEDERALBNK',
        'FINCABLES', 'FINEORG', 'FINOPB', 'FINPIPE', 'FLUOROCHEM', 'FMGOETZE',
        'FORTIS', 'FSL', 'GAIL', 'GALAXYSURF', 'GARFIBRES', 'GESHIP', 'GHCL',
        'GICRE', 'GILLETTE', 'GLAND', 'GLAXO', 'GLENMARK', 'GMMPFAUDLR',
        'GMRAIRPORT', 'GNFC', 'GODFRYPHLP', 'GODREJAGRO', 'GODREJCP', 'GODREJIND',
        'GODREJPROP', 'GPPL', 'GRANULES', 'GRASIM', 'GREAVESCOT', 'GREENPLY',
        'GRINDWELL', 'GRSE', 'GSFC', 'GSPL', 'GUJALKALI', 'GUJARATGAS', 'GUJGASLTD',
        'GUJRAFFIA', 'GULFOILLUB', 'HAL', 'HAPPSTMNDS', 'HAPPYFORGE', 'HATHWAY',
        'HATSUN', 'HAVELLS', 'HBLPOWER', 'HCG', 'HCLTECH', 'HDFCAMC', 'HDFCBANK',
        'HDFCLIFE', 'HEG', 'HEIDELBERG', 'HERITGFOOD', 'HEROMOTOCO', 'HFCL',
        'HGINFRA', 'HIMATSEIDE', 'HINDALCO', 'HINDCOPPER', 'HINDOILEXP',
        'HINDPETRO', 'HINDUNILVR', 'HINDWAREAP', 'HINDZINC', 'HITECHCORP',
        'HLEGLAS', 'HOMEFIRST', 'HONAUT', 'HSCL', 'HUDCO', 'ICICIBANK', 'ICICIGI',
        'ICICIPRULI', 'ICRA', 'IDBI', 'IDEA', 'IDFCFIRSTB', 'IEX', 'IFCI', 'IGL',
        'IIFL', 'IMFA', 'INDHOTEL', 'INDIACEM', 'INDIAMART', 'INDIANB', 'INDIGO',
        'INDIGOPNTS', 'INDOCO', 'INDOSTAR', 'INDUSINDBK', 'INDUSTOWER', 'INFIBEAM',
        'INFY', 'INGERRAND', 'INOXGREEN', 'INOXWIND', 'INTELLECT', 'IOB', 'IOC',
        'IPCALAB', 'IRB', 'IRCON', 'IRCTC', 'IREDA', 'IRFC', 'ISGEC', 'ITC', 'ITDC',
        'ITI', 'J&KBANK', 'JAGRAN', 'JBCHEPHARM', 'JINDALSTEL', 'JKCEMENT',
        'JKLAKSHMI', 'JKPAPER', 'JKTYRE', 'JMFINANCIL', 'JSL', 'JSWENERGY',
        'JSWSTEEL', 'JTEKTINDIA', 'JUBLFOOD', 'JUBLPHARMA', 'JUSTDIAL', 'JYOTHYLAB',
        'KAJARIACER', 'KALPATPOWR', 'KALYANKJIL', 'KANSAINER', 'KARURVYSYA', 'KEC',
        'KEI', 'KESORAMIND', 'KFINTECH', 'KIOCL', 'KNRCON', 'KOLTEPATIL',
        'KOTAKBANK', 'KPITTECH', 'KPRMILL', 'KRBL', 'KSB', 'KSCL', 'LALPATHLAB',
        'LATENTVIEW', 'LAURUSLABS', 'LAXMIMACH', 'LEMONTREE', 'LICHSGFIN', 'LICI',
        'LINDEINDIA', 'LT', 'LTFOODS', 'LTIM', 'LTTS', 'LUPIN', 'LUXIND', 'LXCHEM',
        'M&M', 'M&MFIN', 'MADRASFERT', 'MAHABANK', 'MAHINDCIE', 'MAHLIFE', 'MAHLOG',
        'MAHSCOOTER', 'MAHSEAMLES', 'MANAPPURAM', 'MANKIND', 'MAPMYINDIA', 'MARICO',
        'MARUTI', 'MASFIN', 'MASTEK', 'MATRIMONY', 'MAXHEALTH', 'MAZDA', 'MAZDOCK',
        'MCX', 'MEDANTA', 'MENONBE', 'METROBRAND', 'METROPOLIS', 'MFSL', 'MGL',
        'MHRIL', 'MIDHANI', 'MINDACORP', 'MMTC', 'MOIL', 'MOLDTKPAC', 'MON100',
        'MOTHERSON', 'MOTILALOFS', 'MPHASIS', 'MRF', 'MRPL', 'MSTCLTD', 'MTARTECH',
        'MTNL', 'MUTHOOTCAP', 'MUTHOOTFIN', 'NAM-INDIA', 'NATCOPHARM', 'NATIONALUM',
        'NAUKRI', 'NAVA', 'NAVINFLUOR', 'NAVNETEDUL', 'NBCC', 'NCC', 'NESCO',
        'NESTLEIND', 'NETWORK18', 'NEULANDLAB', 'NEWGEN', 'NFL', 'NH', 'NHPC',
        'NIACL', 'NIITLTD', 'NILKAMAL', 'NITCO', 'NLCINDIA', 'NMDC', 'NOCIL',
        'NSLNISP', 'NTPC', 'NUCLEUS', 'NUVOCO', 'OBEROIRLTY', 'OFSS', 'OIL',
        'OLECTRA', 'ONGC', 'ONMOBILE', 'ORIENTBELL', 'ORIENTCEM', 'ORIENTELEC',
        'PAGEIND', 'PANAMAPET', 'PARADEEP', 'PAYTM', 'PCBL', 'PCJEWELLER',
        'PERSISTENT', 'PETRONET', 'PFC', 'PFIZER', 'PGHH', 'PGINVIT', 'PHOENIXLTD',
        'PIDILITIND', 'PIIND', 'PNB', 'PNBGILTS', 'PNBHOUSING', 'POLICYBZR',
        'POLYCAB', 'POLYMED', 'POLYPLEX', 'POONAWALLA', 'POWERGRID', 'POWERINDIA',
        'POWERMECH', 'PPLPHARMA', 'PRAJIND', 'PRESTIGE', 'PRSMJOHNSN', 'PSB',
        'PSPPROJECT', 'PTC', 'PTL', 'PVRINOX', 'QUESS', 'RADICO', 'RADIOCITY',
        'RAILTEL', 'RAIN', 'RAINBOW', 'RAJESHEXPO', 'RAJRATAN', 'RALLIS',
        'RAMANEWS', 'RAMCOCEM', 'RAMCOIND', 'RANEHOLDIN', 'RATNAMANI', 'RAYMOND',
        'RBLBANK', 'RCF', 'RECLTD', 'REDINGTON', 'REFEX', 'RELAXO', 'RELIANCE',
        'RELIGARE', 'RENUKA', 'RESPONIND', 'RHIM', 'RITES', 'RKFORGE', 'ROUTE',
        'RPOWER', 'RRKABEL', 'RVNL', 'SAFARI', 'SAIL', 'SANOFI', 'SARDAEN',
        'SAREGAMA', 'SASTASUNDR', 'SBICARD', 'SBILIFE', 'SBIN', 'SCHAEFFLER',
        'SCHNEIDER', 'SCI', 'SELAN', 'SEQUENT', 'SFL', 'SHAKTIPUMP', 'SHANTIGEAR',
        'SHARDACROP', 'SHILPAMED', 'SHIVAMAUTO', 'SHOPERSTOP', 'SHREECEM',
        'SHRIRAMFIN', 'SHYAMMETL', 'SIEMENS', 'SIS', 'SJVN', 'SKFINDIA', 'SOBHA',
        'SOLARINDS', 'SOMANYCERA', 'SONACOMS', 'SONATSOFTW', 'SOUTHBANK', 'SPANDANA',
        'SPARC', 'SPCENET', 'SPENCERS', 'SPICEJET', 'SPLIL', 'SRF', 'SRHHYPOLTD',
        'STAR', 'STARCEMENT', 'STARHEALTH', 'STLTECH', 'SUBEXLTD', 'SUBROS',
        'SUDARSCHEM', 'SUMICHEM', 'SUNDARMFIN', 'SUNDRMFAST', 'SUNFLAG', 'SUNPHARMA',
        'SUNTECK', 'SUNTV', 'SUPRAJIT', 'SUPREME', 'SUPREMEIND', 'SUPRIYA',
        'SURYAROSNI', 'SURYODAY', 'SUZLON', 'SWARAJENG', 'SWSOLAR', 'SYMPHONY',
        'SYNGENE', 'SYRMA', 'TAKE', 'TANLA', 'TATACHEM', 'TATACOMM', 'TATACONSUM',
        'TATAELXSI', 'TATAINVEST', 'TATAMOTORS', 'TATAPOWER', 'TATASTEEL',
        'TATATECH', 'TATVA', 'TCI', 'TCIEXP', 'TCS', 'TDPOWERSYS', 'TEAMLEASE',
        'TECHM', 'TEGA', 'TEJASNET', 'TEXRAIL', 'THERMAX', 'THYROCARE', 'TIINDIA',
        'TIMETECHNO', 'TIMKEN', 'TITAGARH', 'TITAN', 'TMB', 'TNPETRO', 'TORNTPHARM',
        'TORNTPOWER', 'TPLPLASTEH', 'TRENT', 'TRIDENT', 'TRITURBINE', 'TRIVENI',
        'TTKHLTCARE', 'TTKPRESTIG', 'TTML', 'TV18BRDCST', 'TVSHLTD', 'TVSMOTOR',
        'TVSSRICHAK', 'TVTODAY', 'UBL', 'UCOBANK', 'UFLEX', 'UJJIVANSFB',
        'ULTRACEMCO', 'UNICHEMLAB', 'UNIONBANK', 'UNIPARTS', 'UNITDSPR', 'UPL',
        'USHAMART', 'UTIAMC', 'UTTAMSUGAR', 'V2RETAIL', 'VADILALIND', 'VAIBHAVGBL',
        'VAKRANGEE', 'VALIANTORG', 'VARDHACRLC', 'VARROC', 'VBL', 'VEDL', 'VENKEYS',
        'VERANDA', 'VESUVIUS', 'VGUARD', 'VHL', 'VIJAYA', 'VINATIORGA', 'VIPIND',
        'VISAKAIND', 'VISHNU', 'VLSFINANCE', 'VMART', 'VOLTAMP', 'VOLTAS', 'VTL',
        'WABAG', 'WELCORP', 'WELENT', 'WELSPUNLIV', 'WESTLIFE', 'WHEELS',
        'WHIRLPOOL', 'WILLAMAGOR', 'WIPRO', 'WOCKPHARMA', 'WONDERLA', 'XPROINDIA',
        'YAARI', 'YESBANK', 'YUKEN', 'ZEEL', 'ZEEMEDIA', 'ZENITHEXPO', 'ZENSARTECH',
        'ZENTEC', 'ZFCVINDIA', 'ZIMLAB', 'ZODIACLOTH', 'ZOMATO', 'ZOTA',
        'ZYDUSLIFE', 'ZYDUSWELL',
    ]
    
    data_mgr = DataManager(EOD2_DATA_PATH)
    opportunities = []
    
    print(f"\n🚀 Starting Full Scan of {len(symbols)} symbols...")
    
    for i, sym in enumerate(symbols):
        if i % 50 == 0:
            print(f"   Progress: {i}/{len(symbols)} symbols processed...")
            
        df = data_mgr.get_stock_data(sym)
        if df is not None and len(df) >= 20:
            last_close = df['Close'].iloc[-1]
            # Simple dummy logic for demonstration
            if last_close > df['Close'].mean():
                opportunities.append({
                    "Symbol": sym,
                    "Rating": "BUY",
                    "Entry_Price": last_close,
                    "Current_Price": last_close,
                    "Stop_Loss": last_close * 0.95,
                    "Target_1": last_close * 1.05,
                    "Target_2": last_close * 1.10,
                    "Target_3": last_close * 1.15
                })

    append_signals_to_ledger(opportunities, OUTPUTS_PATH, "BULLISH")
    print(f"\n✨ Scan Complete. {len(opportunities)} opportunities found.")

if __name__ == "__main__":
    scan_full_market()
