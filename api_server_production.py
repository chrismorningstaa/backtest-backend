"""
Flask API Server for Wallet Backtest - PRODUCTION VERSION
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import subprocess
import json
import os
import tempfile
import traceback

app = Flask(__name__)

# CORS Configuration - Update with your Vercel domain
ALLOWED_ORIGINS = [
    'http://localhost:3000',
    'https://your-app.vercel.app',  # UPDATE THIS
    'https://*.vercel.app'  # Allow all Vercel preview deployments
]

CORS(app, origins=ALLOWED_ORIGINS, supports_credentials=True)

# Configuration
MAX_FILE_SIZE = 200 * 1024 * 1024  # 200MB
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

@app.route('/api/backtest', methods=['POST'])
def run_backtest():
    """Run backtest with uploaded CSV files and configuration"""
    
    try:
        # Get uploaded files
        ohlcv_file = request.files.get('ohlcv')
        transactions_file = request.files.get('transactions')
        wallets_file = request.files.get('wallets')
        config_str = request.form.get('config', '{}')
        
        if not all([ohlcv_file, transactions_file, wallets_file]):
            return jsonify({
                'success': False,
                'error': 'Missing required CSV files (need: ohlcv, transactions, wallets)'
            }), 400
        
        # Parse config
        try:
            config = json.loads(config_str)
        except Exception as e:
            return jsonify({
                'success': False,
                'error': f'Invalid config JSON: {str(e)}'
            }), 400
        
        # Create temporary directory for uploaded files
        with tempfile.TemporaryDirectory() as temp_dir:
            # Save uploaded files
            ohlcv_path = os.path.join(temp_dir, 'ohlcv.csv')
            transactions_path = os.path.join(temp_dir, 'transactions.csv')
            wallets_path = os.path.join(temp_dir, 'wallets.csv')
            
            ohlcv_file.save(ohlcv_path)
            transactions_file.save(transactions_path)
            wallets_file.save(wallets_path)
            
            # Create config with file paths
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
                json.dump(config_with_paths, f, indent=2)
            
            # Run the Python backtest script
            result = subprocess.run(
                ['python3', 'backtesting_trade_model.py', '--config', config_file],
                capture_output=True,
                text=True,
                timeout=7200  # 2 hour timeout
            )
            
            if result.returncode != 0:
                return jsonify({
                    'success': False,
                    'error': result.stderr or result.stdout or "Script failed with no error message"
                }), 500
            
            # Read the results
            results_dir = 'wallet_following_backtest_results'
            
            if not os.path.exists(results_dir):
                return jsonify({
                    'success': False,
                    'error': 'Results directory not created'
                }), 500
            
            # Find the latest summary file
            summary_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_summary_')]
            
            if not summary_files:
                return jsonify({
                    'success': False,
                    'error': 'No summary file found'
                }), 500
            
            latest_summary = max(summary_files)
            summary_path = os.path.join(results_dir, latest_summary)
            
            with open(summary_path, 'r') as f:
                summary_data = json.load(f)
            
            # Load trades CSV (limited to first 100 for performance)
            trades_list = []
            trades_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_trades_')]
            
            if trades_files:
                import pandas as pd
                latest_trades = max(trades_files)
                trades_path = os.path.join(results_dir, latest_trades)
                trades_df = pd.read_csv(trades_path)
                
                # Convert to list of dicts (limit to first 100)
                for idx, row in trades_df.head(100).iterrows():
                    trades_list.append({
                        'id': int(idx),
                        'mintAddress': str(row.get('mint_address', '')),
                        'signalWallet': str(row.get('signal_wallet', '')),
                        'entryPrice': float(row.get('entry_price', 0)),
                        'entryTime': str(row.get('entry_time', '')),
                        'exitPrice': float(row.get('exit_price', 0)),
                        'exitTime': str(row.get('exit_time', '')),
                        'exitReason': str(row.get('exit_reason', '')),
                        'profitPct': float(row.get('profit_pct', 0)),
                        'profitUsd': float(row.get('profit_usd', 0)),
                        'durationSeconds': int(row.get('duration_seconds', 0))
                    })
            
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
                'trades': trades_list
            }
            
            return jsonify(response)
        
    except subprocess.TimeoutExpired:
        return jsonify({
            'success': False,
            'error': 'Backtest timed out after 2 hours'
        }), 500
    except Exception as e:
        print(f"Error: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'error': f'{type(e).__name__}: {str(e)}'
        }), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    """Simple health check endpoint"""
    return jsonify({
        'status': 'ok',
        'service': 'Wallet Backtest API',
        'version': '1.0'
    })

@app.route('/', methods=['GET'])
def home():
    """Root endpoint"""
    return jsonify({
        'message': 'Wallet Backtest API',
        'endpoints': {
            'health': '/api/health',
            'backtest': '/api/backtest (POST)'
        }
    })

if __name__ == '__main__':
    # Production configuration
    port = int(os.environ.get('PORT', 5000))
    app.run(
        host='0.0.0.0',
        port=port,
        debug=False,  # Never use debug in production
        threaded=True
    )