"""
ASYNC VERSION - Flask API with Progress Updates
Backtest runs in background, frontend polls for progress
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import subprocess
import json
import os
import tempfile
import traceback
import threading
import time
from datetime import datetime

app = Flask(__name__)
CORS(app)

# Store active backtests
active_backtests = {}

class BacktestJob:
    def __init__(self, job_id):
        self.job_id = job_id
        self.status = 'running'  # running, completed, failed
        self.progress = 0  # 0-100
        self.message = 'Starting backtest...'
        self.result = None
        self.error = None
        self.start_time = datetime.now()
        
def run_backtest_async(job_id, ohlcv_path, transactions_path, wallets_path, config):
    """Run backtest in background thread"""
    job = active_backtests[job_id]
    
    try:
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
        
        config_file = os.path.join(os.path.dirname(ohlcv_path), 'backtest_config.json')
        with open(config_file, 'w') as f:
            json.dump(config_with_paths, f, indent=2)
        
        job.message = 'Running Python script...'
        job.progress = 10
        
        # Run the Python backtest script
        result = subprocess.run(
            ['python', 'backtesting_trade_model.py', '--config', config_file],
            capture_output=True,
            text=True,
            timeout=3600  # 1 hour
        )
        
        if result.returncode != 0:
            job.status = 'failed'
            job.error = result.stderr or result.stdout or "Script failed"
            return
        
        job.message = 'Reading results...'
        job.progress = 90
        
        # Read results
        results_dir = 'wallet_following_backtest_results'
        summary_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_summary_')]
        
        if not summary_files:
            job.status = 'failed'
            job.error = 'No summary file found'
            return
        
        latest_summary = max(summary_files)
        summary_path = os.path.join(results_dir, latest_summary)
        
        with open(summary_path, 'r') as f:
            summary_data = json.load(f)
        
        # Load trades CSV
        trades_files = [f for f in os.listdir(results_dir) if f.startswith('wallet_backtest_trades_')]
        trades_list = []
        
        if trades_files:
            import pandas as pd
            latest_trades = max(trades_files)
            trades_path = os.path.join(results_dir, latest_trades)
            trades_df = pd.read_csv(trades_path)
            
            # Convert to list of dicts for frontend (limit to first 100 for performance)
            for idx, row in trades_df.head(100).iterrows():
                trades_list.append({
                    'id': idx,
                    'mintAddress': row.get('mint_address', ''),
                    'signalWallet': row.get('signal_wallet', ''),
                    'entryPrice': float(row.get('entry_price', 0)),
                    'entryTime': str(row.get('entry_time', '')),
                    'exitPrice': float(row.get('exit_price', 0)),
                    'exitTime': str(row.get('exit_time', '')),
                    'exitReason': row.get('exit_reason', ''),
                    'profitPct': float(row.get('profit_pct', 0)),
                    'profitUsd': float(row.get('profit_usd', 0)),
                    'durationSeconds': int(row.get('duration_seconds', 0))
                })
        
        # Transform data
        job.result = {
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
        
        job.status = 'completed'
        job.progress = 100
        job.message = 'Backtest completed!'
        
    except Exception as e:
        job.status = 'failed'
        job.error = f'{type(e).__name__}: {str(e)}\n\n{traceback.format_exc()}'

@app.route('/api/backtest', methods=['POST'])
def start_backtest():
    """Start backtest in background"""
    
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
        
        config = json.loads(config_str)
        
        # Create job ID
        job_id = f"backtest_{int(time.time())}"
        
        # Save files to temp directory (keep directory alive by not using context manager)
        temp_dir = tempfile.mkdtemp()
        
        ohlcv_path = os.path.join(temp_dir, 'ohlcv.csv')
        transactions_path = os.path.join(temp_dir, 'transactions.csv')
        wallets_path = os.path.join(temp_dir, 'wallets.csv')
        
        ohlcv_file.save(ohlcv_path)
        transactions_file.save(transactions_path)
        wallets_file.save(wallets_path)
        
        # Create job
        job = BacktestJob(job_id)
        active_backtests[job_id] = job
        
        # Start background thread
        thread = threading.Thread(
            target=run_backtest_async,
            args=(job_id, ohlcv_path, transactions_path, wallets_path, config)
        )
        thread.daemon = True
        thread.start()
        
        return jsonify({
            'success': True,
            'jobId': job_id,
            'message': 'Backtest started'
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/backtest/<job_id>/status', methods=['GET'])
def get_backtest_status(job_id):
    """Get status of running backtest"""
    
    if job_id not in active_backtests:
        return jsonify({
            'success': False,
            'error': 'Job not found'
        }), 404
    
    job = active_backtests[job_id]
    
    response = {
        'success': True,
        'status': job.status,
        'progress': job.progress,
        'message': job.message,
        'elapsedTime': (datetime.now() - job.start_time).total_seconds()
    }
    
    if job.status == 'completed':
        response['result'] = job.result
        # Clean up after 60 seconds
        threading.Timer(60, lambda: active_backtests.pop(job_id, None)).start()
    
    if job.status == 'failed':
        response['error'] = job.error
    
    return jsonify(response)

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    print("="*60)
    print("Flask API Server - ASYNC MODE")
    print("="*60)
    print(f"Server running at: http://localhost:5000")
    print(f"Supports long-running backtests with progress updates")
    print("="*60)
    
    app.run(debug=True, port=5000)