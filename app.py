from flask import Flask, request, jsonify
import yfinance as yf
import pandas as pd
import numpy as np

app = Flask(__name__)


@app.route('/fetch_financials', methods=['POST'])
def fetch_financials():
    try:
        ticker_symbol = request.json.get('ticker')
        stock = yf.Ticker(ticker_symbol)

        # 1. Försök hämta finansiell data (Resultaträkning)
        fin = stock.financials

        # 2. FALLBACK: Om den gamla metoden är tom, prova den nya metoden
        if fin is None or fin.empty:
            fin = stock.income_stmt

        # 3. Om den FORTFARANDE är tom, kasta ett fel
        if fin is None or fin.empty:
            return jsonify({'status': 'error',
                            'message': 'Ingen finansiell historik hittades för denna ticker. Yahoo Finance blockerar eventuellt förfrågan.'})

        # Ta upp till de 4 senaste åren
        num_cols = min(4, len(fin.columns))
        fin = fin.iloc[:, :num_cols]
        years = [str(col)[:4] for col in fin.columns]

        metrics = ['Total Revenue', 'EBITDA', 'EBIT', 'Net Income']
        historical_data = {'År': years}

        for metric in metrics:
            if metric in fin.index:
                historical_data[metric] = [
                    round(val / 1000000, 1) if pd.notna(val) else 0
                    for val in fin.loc[metric].values
                ]
            else:
                historical_data[metric] = ['N/A'] * len(years)

        # Hämta aktuella nyckeltal
        info = stock.info

        def safe_get_ratio(key):
            val = info.get(key)
            return round(val, 2) if val is not None else 'N/A'

        ratios = {
            'P/E (Trailing)': safe_get_ratio('trailingPE'),
            'P/E (Forward)': safe_get_ratio('forwardPE'),
            'P/S (Trailing)': safe_get_ratio('priceToSalesTrailing12Months'),
            'EV/EBITDA': safe_get_ratio('enterpriseToEbitda'),
            'Vinstmarginal (%)': round(info.get('profitMargins', 0) * 100, 2) if info.get('profitMargins') else 'N/A',
            'Aktiekurs': info.get('currentPrice', 'N/A')
        }

        return jsonify({
            'status': 'success',
            'historical': historical_data,
            'ratios': ratios
        })

    except Exception as e:
        # Fånga upp och skicka tillbaka exakt vad som kraschade
        return jsonify({'status': 'error', 'message': f'Systemfel: {str(e)}'}), 400


@app.route('/calculate_dcf', methods=['POST'])
def calculate_dcf():
    try:
        data = request.json
        ticker_symbol = data.get('ticker')

        proj_years = int(data.get('projection_years', 5))
        base_revenue = float(data.get('base_revenue', 0))
        net_margin = float(data.get('net_margin', 0))
        fcf_margin = float(data.get('fcf_margin', 0))
        cagr = float(data.get('cagr', 0))
        exit_pe = float(data.get('exit_pe', 15))
        wacc = float(data.get('wacc', 0.10))
        net_debt = float(data.get('net_debt', 0))

        projections = []
        discounted_fcfs = []
        current_revenue = base_revenue

        for year in range(1, proj_years + 1):
            current_revenue *= (1 + cagr)
            net_income = current_revenue * net_margin
            fcf = current_revenue * fcf_margin

            discount_factor = (1 + wacc) ** year
            pv_fcf = fcf / discount_factor

            discounted_fcfs.append(pv_fcf)
            projections.append({
                'År': year,
                'Omsättning': round(current_revenue, 1),
                'Net Income': round(net_income, 1),
                'FCF': round(fcf, 1)
            })

        terminal_year_net_income = projections[-1]['Net Income']
        terminal_equity_value = terminal_year_net_income * exit_pe
        pv_terminal_value = terminal_equity_value / ((1 + wacc) ** proj_years)

        sum_pv_fcf = sum(discounted_fcfs)
        estimated_total_equity_value = sum_pv_fcf + pv_terminal_value - net_debt

        return jsonify({
            'status': 'success',
            'ticker': ticker_symbol.upper() if ticker_symbol else "OKÄND",
            'projections': projections,
            'valuation': {
                'sum_pv_fcf': round(sum_pv_fcf, 1),
                'terminal_value': round(terminal_equity_value, 1),
                'pv_terminal_value': round(pv_terminal_value, 1),
                'net_debt': net_debt,
                'estimated_equity_value': round(estimated_total_equity_value, 1)
            }
        })

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400


if __name__ == '__main__':
    app.run(debug=True, port=5000)