"""
Simple Flask API to connect React UI with Python Backtest

Install: pip install flask flask-cors

Run: python api_server.py
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import subprocess
import json
import os
import tempfile

app = Flask(__name__)
CORS(app)  # Enable CORS for React frontend

@app.route('/api/backtest', methods=['POST'])
def run_backtest():
    """
    Run backtest with uploaded CSV files and configuration
    
    Expects multipart/form-data with:
    - ohlcv: CSV file
    - transactions: CSV file
    - wallets: CSV file
    - config: JSON string with strategy parameters
    """
    try:
        # Get uploaded files
        ohlcv_file = request.files.get('ohlcv')
        transactions_file = request.files.get('transactions')
        wallets_file = request.files.get('wallets')
        config_str = request.form.get('config', '{}')
        
        if not all([ohlcv_file, transactions_file, wallets_file]):
            return jsonify({
                'success': False,
                'error': 'Missing required CSV files'
            }), 400
        
        # Parse config
        config = json.loads(config_str)
        
        # Create temporary directory for uploaded files
        with tempfile.TemporaryDirectory() as temp_dir:
            # Save uploaded files
            ohlcv_path = os.path.join(temp_dir, 'ohlcv.csv')
            transactions_path = os.path.join(temp_dir, 'transactions.csv')
            wallets_path = os.path.join(temp_dir, 'wallets.csv')
            
            ohlcv_file.save(ohlcv_path)
            transactions_file.save(transactions_path)
            wallets_file.save(wallets_path)
            
            # Update backtest script configuration
            # The config will be written to a JSON file that your Python script reads
            config_with_paths = {
                'ohlcv_path': ohlcv_path,
                'transactions_path': transactions_path,
                'wallets_path': wallets_path,
                'entryDelaySeconds': config.get('entryDelaySeconds', 1),
                'useEma200Filter': config.get('useEma200Filter', True),
                'takeProfitPct': config.get('takeProfitPct', 20.0),
                'stopLossPct': config.get('stopLossPct', 10.0),
                'maxHoldSeconds': config.get('maxHoldSeconds', 3600),
                'positionSizeUsd': config.get('positionSizeUsd', 100.0),
                'filterByWallets': config.get('filterByWallets', True)
            }
            
            config_file = os.path.join(temp_dir, 'backtest_config.json')
            with open(config_file, 'w') as f:
                json.dump(config_with_paths, f)
            
            # Run the Python backtest script
            # Make sure the script name matches your actual file name
            result = subprocess.run(
                ['python', 'backtesting_trade_model.py', '--config', config_file],
                capture_output=True,
                text=True,
                timeout=3600  # 1 hour timeout (increased from 300 seconds for large datasets)
            )
            
            if result.returncode != 0:
                return jsonify({
                    'success': False,
                    'error': result.stderr
                }), 500
            
            # Read the results
            results_dir = 'wallet_following_backtest_results'
            
            # Find the latest summary file
            summary_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_summary_')]
            if not summary_files:
                return jsonify({
                    'success': False,
                    'error': 'No summary file found'
                }), 500
            
            latest_summary = max(summary_files)
            
            with open(os.path.join(results_dir, latest_summary), 'r') as f:
                summary_data = json.load(f)
            
            # Transform data to match frontend expectations
            response = {
                'success': True,
                'results': {
                    'totalSignals': summary_data['performance']['total_signals'],
                    'totalTrades': summary_data['performance']['total_trades'],
                    'winningTrades': summary_data['performance']['winning_trades'],
                    'losingTrades': summary_data['performance']['losing_trades'],
                    'winRate': summary_data['performance']['win_rate_pct'],
                    'totalProfitUsd': summary_data['performance']['total_profit_usd'],
                    'avgProfitPct': summary_data['performance']['avg_profit_pct'],
                    'avgDurationSeconds': summary_data['performance']['avg_duration_seconds'],
                    'exitReasons': summary_data['performance']['exit_reasons']
                },
                'trades': []  # Load from trades CSV if needed
            }
            
            return jsonify(response)
        
    except subprocess.TimeoutExpired:
        return jsonify({
            'success': False,
            'error': 'Backtest timed out after 5 minutes'
        }), 500
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    """Simple health check endpoint"""
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    print("="*50)
    print("Flask API Server for Wallet Backtest")
    print("="*50)
    print("Server running at: http://localhost:5000")
    print("React app should call: http://localhost:5000/api/backtest")
    print("="*50)
    print()
    
    app.run(debug=True, port=5000)