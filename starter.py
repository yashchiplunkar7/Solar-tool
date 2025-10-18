# streamlit_solar_tool.py

import streamlit as st
import requests
import math
import pandas as pd
import matplotlib.pyplot as plt

# Constants
COST_PER_KW = 43756
OPEX_PER_KW = 1100
PANEL_EFFICIENCY = 0.20
INVERTER_EFFICIENCY = 0.98
DEGRADATION_RATE = 0.006
EXPORT_RATE = 3.1
EFFECTIVE_TARIFF = 6.5
CO2_FACTOR = 0.8
INFLATION_RATE = 0.05
DISCOUNT_RATE = 0.02

# Subsidy logic
def get_subsidy(system_size):
    if system_size <= 1:
        return 30000
    elif system_size <= 2:
        return 60000
    elif system_size <= 3:
        return 78000
    elif system_size <= 5:
        return 78000
    else:
        return 78000

# Convert PIN to lat/long using OpenCage Geocoding API (you can use Google too)
def get_lat_lon_from_pin(pin_code):
    GEOCODE_API_KEY = "YOUR_OPENCAGE_API_KEY"
    url = f"https://api.opencagedata.com/geocode/v1/json?q={pin_code}&key={GEOCODE_API_KEY}"
    response = requests.get(url)
    if response.status_code == 200:
        results = response.json()["results"]
        if results:
            geometry = results[0]["geometry"]
            return geometry["lat"], geometry["lng"]
    return None, None

# Fetch solar irradiance from PVGIS API (average daily GHI)
def fetch_irradiance(lat, lon):
    url = (
        f"https://re.jrc.ec.europa.eu/api/v5_2/PVcalc?lat={lat}&lon={lon}"
        f"&peakpower=1&loss=14&outputformat=json"
    )
    response = requests.get(url)
    if response.status_code == 200:
        data = response.json()
        if "outputs" in data and "monthly" in data["outputs"]:
            monthly = data["outputs"]["monthly"]
            avg_daily_irradiance = sum(month["E_d"] for month in monthly) / 12
            return avg_daily_irradiance / 1000  # convert Wh to kWh
    return 5.0  # fallback default if API fails

# Main calculator function
def calculate_outputs(data):
    area = data['area']
    type_ = data['space_type']
    is_shaded = data['shading']
    monthly_bill = data['monthly_bill']
    lat, lon = get_lat_lon_from_pin(data['pin_code'])
    if not lat:
        return None

    derating = 0.80 if is_shaded else 1.00

    if type_ == "Rooftop":
        system_size = area / 80
    else:
        system_size = area / 200

    irradiance = fetch_irradiance(lat, lon)
    annual_output = irradiance * 365 * system_size * PANEL_EFFICIENCY * INVERTER_EFFICIENCY * derating

    monthly_gen = annual_output / 12
    monthly_cons = monthly_bill / EFFECTIVE_TARIFF

    if monthly_gen > monthly_cons:
        export = monthly_gen - monthly_cons
        revenue = export * EXPORT_RATE
        monthly_profit = revenue
    else:
        net_load = monthly_cons - monthly_gen
        cost = net_load * EFFECTIVE_TARIFF
        monthly_profit = -cost

    capex = system_size * COST_PER_KW
    subsidy = get_subsidy(system_size)
    net_capex = capex - subsidy

    outputs = []
    cumulative_profit = 0
    npv = 0
    opex = system_size * OPEX_PER_KW

    for year in range(1, 31):
        degraded_output = annual_output * ((1 - DEGRADATION_RATE) ** year)
        annual_revenue = degraded_output * EFFECTIVE_TARIFF
        annual_opex = opex * ((1 + INFLATION_RATE) ** year)
        annual_net = annual_revenue - annual_opex
        cumulative_profit += annual_net
        npv += annual_net / ((1 + DISCOUNT_RATE) ** year)
        outputs.append({
            'year': year,
            'output_kwh': degraded_output,
            'revenue': annual_revenue,
            'opex': annual_opex,
            'net_profit': annual_net,
            'cumulative': cumulative_profit
        })

    payback_year = next((o['year'] for o in outputs if o['cumulative'] >= net_capex), None)
    total_co2_savings = sum(o['output_kwh'] for o in outputs) * CO2_FACTOR

    return {
        'system_size': system_size,
        'annual_output': annual_output,
        'net_capex': net_capex,
        'subsidy': subsidy,
        'payback_year': payback_year,
        'npv': npv,
        'total_co2_savings': total_co2_savings,
        'cashflow': outputs
    }

# Streamlit UI
st.title("Solar Potential & Financial Tool (Maharashtra)")

st.sidebar.header("User Inputs")
pin_code = st.sidebar.number_input("PIN Code", value=400001)
space_type = st.sidebar.selectbox("Space Type", ["Rooftop", "Land"])
area = st.sidebar.number_input("Available Area", value=1000)
area_unit = st.sidebar.selectbox("Area Unit", ["sqft"])  # Extend to m² later
shading = st.sidebar.radio("Is the area shaded?", ["No", "Yes"]) == "Yes"
monthly_bill = st.sidebar.number_input("Monthly Bill (₹)", value=1500)

if st.sidebar.button("Calculate Solar Potential"):
    input_data = {
        'pin_code': pin_code,
        'space_type': space_type,
        'area': area,
        'shading': shading,
        'monthly_bill': monthly_bill
    }

    results = calculate_outputs(input_data)

    if results:
        st.subheader("System Summary")
        st.write(f"**System Size:** {results['system_size']:.2f} kW")
        st.write(f"**Annual Output (Year 1):** {results['annual_output']:.0f} kWh")
        st.write(f"**CAPEX (After Subsidy):** ₹{results['net_capex']:.0f}")
        st.write(f"**Subsidy Applied:** ₹{results['subsidy']:.0f}")
        st.write(f"**NPV (30 years):** ₹{results['npv']:.0f}")
        st.write(f"**Payback Year:** {results['payback_year']}")
        st.write(f"**Total CO₂ Saved:** {results['total_co2_savings']:.0f} kg")

        st.subheader("Annual Cashflow Table")
        df = pd.DataFrame(results['cashflow'])
        st.dataframe(df.style.format({
            'output_kwh': '{:,.0f}',
            'revenue': '₹{:,.0f}',
            'opex': '₹{:,.0f}',
            'net_profit': '₹{:,.0f}',
            'cumulative': '₹{:,.0f}'
        }))

        st.subheader("Annual Output & Net Profit (Chart)")
        fig, ax1 = plt.subplots()
        ax2 = ax1.twinx()
        ax1.plot(df['year'], df['output_kwh'], 'g-', label='Energy Output (kWh)')
        ax2.plot(df['year'], df['net_profit'], 'b--', label='Net Profit (₹)')

        ax1.set_xlabel('Year')
        ax1.set_ylabel('Energy Output (kWh)', color='g')
        ax2.set_ylabel('Net Profit (₹)', color='b')
        fig.tight_layout()
        st.pyplot(fig)
    else:
        st.error("Could not retrieve solar data for the entered PIN code.")
