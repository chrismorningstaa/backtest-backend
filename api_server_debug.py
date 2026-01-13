"""
DEBUG VERSION - Flask API Server
This version has extra logging to help diagnose issues
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import subprocess
import json
import os
import tempfile
import traceback

app = Flask(__name__)
CORS(app)  # Enable CORS for React frontend

@app.route('/api/backtest', methods=['POST'])
def run_backtest():
    """Run backtest with uploaded CSV files and configuration"""
    
    print("\n" + "="*60)
    print("BACKTEST REQUEST RECEIVED")
    print("="*60)
    
    try:
        # Get uploaded files
        ohlcv_file = request.files.get('ohlcv')
        transactions_file = request.files.get('transactions')
        wallets_file = request.files.get('wallets')
        config_str = request.form.get('config', '{}')
        
        print(f"Files received:")
        print(f"  OHLCV: {ohlcv_file.filename if ohlcv_file else 'MISSING'}")
        print(f"  Transactions: {transactions_file.filename if transactions_file else 'MISSING'}")
        print(f"  Wallets: {wallets_file.filename if wallets_file else 'MISSING'}")
        print(f"  Config: {config_str}")
        
        if not all([ohlcv_file, transactions_file, wallets_file]):
            print("ERROR: Missing required CSV files")
            return jsonify({
                'success': False,
                'error': 'Missing required CSV files (need: ohlcv, transactions, wallets)'
            }), 400
        
        # Parse config
        try:
            config = json.loads(config_str)
            print(f"Config parsed successfully: {config}")
        except Exception as e:
            print(f"ERROR: Failed to parse config: {e}")
            return jsonify({
                'success': False,
                'error': f'Invalid config JSON: {str(e)}'
            }), 400
        
        # Create temporary directory for uploaded files
        with tempfile.TemporaryDirectory() as temp_dir:
            print(f"\nTemp directory created: {temp_dir}")
            
            # Save uploaded files
            ohlcv_path = os.path.join(temp_dir, 'ohlcv.csv')
            transactions_path = os.path.join(temp_dir, 'transactions.csv')
            wallets_path = os.path.join(temp_dir, 'wallets.csv')
            
            print(f"\nSaving files:")
            ohlcv_file.save(ohlcv_path)
            print(f"  ✓ OHLCV saved: {ohlcv_path}")
            
            transactions_file.save(transactions_path)
            print(f"  ✓ Transactions saved: {transactions_path}")
            
            wallets_file.save(wallets_path)
            print(f"  ✓ Wallets saved: {wallets_path}")
            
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
            
            print(f"\n✓ Config file created: {config_file}")
            print(f"Config contents:")
            print(json.dumps(config_with_paths, indent=2))
            
            # Check if Python script exists
            script_path = 'backtesting_trade_model.py'
            if not os.path.exists(script_path):
                print(f"\nERROR: Python script not found: {script_path}")
                print(f"Current directory: {os.getcwd()}")
                print(f"Files in current directory: {os.listdir('.')}")
                return jsonify({
                    'success': False,
                    'error': f'Python script not found: {script_path}'
                }), 500
            
            print(f"\n✓ Python script found: {script_path}")
            
            # Run the Python backtest script
            print(f"\nRunning Python script...")
            print(f"Command: python {script_path} --config {config_file}")
            
            result = subprocess.run(
                ['python', script_path, '--config', config_file],
                capture_output=True,
                text=True,
                timeout=3600  # 5 minute timeout
            )
            
            print(f"\n" + "="*60)
            print(f"PYTHON SCRIPT OUTPUT:")
            print(f"="*60)
            print(result.stdout)
            
            if result.stderr:
                print(f"\n" + "="*60)
                print(f"PYTHON SCRIPT ERRORS:")
                print(f"="*60)
                print(result.stderr)
            
            if result.returncode != 0:
                print(f"\nERROR: Script failed with return code: {result.returncode}")
                return jsonify({
                    'success': False,
                    'error': result.stderr or result.stdout or "Script failed with no error message"
                }), 500
            
            # Read the results
            results_dir = 'wallet_following_backtest_results'
            
            if not os.path.exists(results_dir):
                print(f"\nERROR: Results directory not found: {results_dir}")
                return jsonify({
                    'success': False,
                    'error': 'Results directory not created'
                }), 500
            
            # Find the latest summary file
            summary_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_summary_')]
            
            if not summary_files:
                print(f"\nERROR: No summary file found in {results_dir}")
                print(f"Files in directory: {os.listdir(results_dir)}")
                return jsonify({
                    'success': False,
                    'error': 'No summary file found'
                }), 500
            
            latest_summary = max(summary_files)
            summary_path = os.path.join(results_dir, latest_summary)
            
            print(f"\n✓ Reading results from: {summary_path}")
            
            with open(summary_path, 'r') as f:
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
            
            print(f"\n✓ Backtest completed successfully!")
            print(f"Results: {response['results']}")
            
            return jsonify(response)
        
    except subprocess.TimeoutExpired:
        print(f"\nERROR: Backtest timed out after 5 minutes")
        return jsonify({
            'success': False,
            'error': 'Backtest timed out after 5 minutes'
        }), 500
    except Exception as e:
        print(f"\nERROR: Unexpected exception:")
        print(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': f'{type(e).__name__}: {str(e)}\n\n{traceback.format_exc()}'
        }), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    """Simple health check endpoint"""
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    print("="*60)
    print("Flask API Server for Wallet Backtest (DEBUG MODE)")
    print("="*60)
    print(f"Server running at: http://localhost:5000")
    print(f"Current directory: {os.getcwd()}")
    print(f"Files in directory: {os.listdir('.')}")
    print("="*60)
    print()
    
    app.run(debug=True, port=5000)