"""
Extract Wallets from Transactions with Full Statistics
=======================================================

This script extracts wallets from transactions and calculates complete
statistics for each wallet, matching the promising_wallets.csv format.

Usage:
    python extract_wallets_from_transactions.py

Output:
    wallets_with_stats.csv - Complete wallet statistics
"""

import pandas as pd
import numpy as np
import re
from collections import defaultdict
from datetime import datetime

# ============================================================================
# CONFIGURATION
# ============================================================================

# Input file
TRANSACTIONS_FILE = 'transactions-data/transact_new.csv'

# Output file
OUTPUT_FILE = 'promising_wallet_20251112.csv'

# Minimum trades to be considered "promising"
MIN_TRADES_FOR_PROMISING = 5
MIN_ROI_FOR_PROMISING = 10.0  # 10% ROI
MIN_WIN_RATE_FOR_PROMISING = 0.5  # 50% win rate

# ============================================================================
# FUNCTIONS
# ============================================================================

def parse_nested_field(text, field_path):
    """Extract field from nested string like: {key1=value1, key2={nested=value}}"""
    if pd.isna(text) or not isinstance(text, str):
        return None
    
    try:
        parts = field_path.split('.')
        current = text
        
        for i, part in enumerate(parts):
            is_last = (i == len(parts) - 1)
            pattern = f"{part}="
            start_idx = current.find(pattern)
            
            if start_idx == -1:
                return None
            
            start_idx += len(pattern)
            value_start = start_idx
            
            if current[value_start:value_start+1] == '{':
                brace_count = 0
                for j in range(value_start, len(current)):
                    if current[j] == '{':
                        brace_count += 1
                    elif current[j] == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            current = current[value_start:j+1]
                            break
            else:
                end_idx = value_start
                for j in range(value_start, len(current)):
                    if current[j] in [',', '}']:
                        end_idx = j
                        break
                else:
                    end_idx = len(current)
                
                if is_last:
                    value = current[value_start:end_idx].strip()
                    return value if value else None
                else:
                    current = current[value_start:end_idx]
        
        return current.strip() if current else None
    except:
        return None

def calculate_wallet_statistics(df):
    """Calculate all statistics for each wallet"""
    
    print(f"\n  Calculating wallet statistics...")
    
    # Group by wallet
    wallet_stats = []
    
    wallets = df['wallet'].unique()
    total_wallets = len(wallets)
    
    for idx, wallet in enumerate(wallets):
        if (idx + 1) % 100 == 0:
            print(f"    Processing wallet {idx + 1}/{total_wallets}...")
        
        wallet_txns = df[df['wallet'] == wallet].copy()
        
        # Basic counts
        num_trades = len(wallet_txns)
        num_buys = len(wallet_txns[wallet_txns['trade_type'] == 'buy'])
        num_sells = len(wallet_txns[wallet_txns['trade_type'] == 'sell'])
        
        # Unique tokens
        num_tokens_traded = wallet_txns['mint'].nunique()
        trades_per_token = num_trades / num_tokens_traded if num_tokens_traded > 0 else 0
        
        # Buy statistics
        buys = wallet_txns[wallet_txns['trade_type'] == 'buy']
        total_buy_usd = buys['price_usd'].sum() if len(buys) > 0 else 0
        total_buy_amount = len(buys)
        avg_buy_price_usd = buys['price_usd'].mean() if len(buys) > 0 else 0
        
        # Sell statistics
        sells = wallet_txns[wallet_txns['trade_type'] == 'sell']
        total_sell_usd = sells['price_usd'].sum() if len(sells) > 0 else 0
        total_sell_amount = len(sells)
        avg_sell_price_usd = sells['price_usd'].mean() if len(sells) > 0 else 0
        
        # ROI calculation
        if total_buy_usd > 0:
            roi_percent = ((total_sell_usd - total_buy_usd) / total_buy_usd) * 100
        else:
            roi_percent = 0.0
        
        # Calculate per-token ROI
        token_rois = []
        for mint in wallet_txns['mint'].unique():
            token_txns = wallet_txns[wallet_txns['mint'] == mint]
            token_buys = token_txns[token_txns['trade_type'] == 'buy']['price_usd'].sum()
            token_sells = token_txns[token_txns['trade_type'] == 'sell']['price_usd'].sum()
            
            if token_buys > 0:
                token_roi = ((token_sells - token_buys) / token_buys) * 100
                token_rois.append(token_roi)
        
        median_token_roi = np.median(token_rois) if len(token_rois) > 0 else 0.0
        profitable_tokens = sum(1 for roi in token_rois if roi > 0)
        profitable_share = profitable_tokens / len(token_rois) if len(token_rois) > 0 else 0.0
        
        # Weighted ROI (by trade size)
        weighted_roi = 0.0
        if total_buy_usd > 0:
            for mint in wallet_txns['mint'].unique():
                token_txns = wallet_txns[wallet_txns['mint'] == mint]
                token_buys = token_txns[token_txns['trade_type'] == 'buy']['price_usd'].sum()
                token_sells = token_txns[token_txns['trade_type'] == 'sell']['price_usd'].sum()
                
                if token_buys > 0:
                    token_roi = ((token_sells - token_buys) / token_buys) * 100
                    weight = token_buys / total_buy_usd
                    weighted_roi += token_roi * weight
        
        # Time between trades
        if len(wallet_txns) > 1:
            wallet_txns_sorted = wallet_txns.sort_values('timestamp')
            time_diffs = wallet_txns_sorted['timestamp'].diff().dt.total_seconds()
            median_time_between_trades_sec = time_diffs.median()
        else:
            median_time_between_trades_sec = 0.0
        
        # Capital invested (max concurrent position value)
        capital_invested_usd = total_buy_usd  # Simplified
        
        # Weighted ROI components
        weighted_roi_float = weighted_roi
        weighted_roi_frac = weighted_roi / 100.0 if weighted_roi != 0 else 0.0
        
        # Is promising?
        is_promising = (
            num_trades >= MIN_TRADES_FOR_PROMISING and
            roi_percent >= MIN_ROI_FOR_PROMISING and
            profitable_share >= MIN_WIN_RATE_FOR_PROMISING
        )
        
        wallet_stats.append({
            'wallet_address': wallet,
            'num_tokens_traded': int(num_tokens_traded),
            'num_trades': int(num_trades),
            'num_buys': int(num_buys),
            'num_sells': int(num_sells),
            'trades_per_token': round(trades_per_token, 2),
            'total_buy_usd': round(total_buy_usd, 6),
            'total_sell_usd': round(total_sell_usd, 6),
            'total_buy_amount': int(total_buy_amount),
            'total_sell_amount': int(total_sell_amount),
            'avg_buy_price_usd': round(avg_buy_price_usd, 8),
            'avg_sell_price_usd': round(avg_sell_price_usd, 8),
            'roi_percent': round(roi_percent, 2),
            'weighted_roi': round(weighted_roi, 2),
            'median_token_roi': round(median_token_roi, 2),
            'profitable_tokens': int(profitable_tokens),
            'median_time_between_trades_sec': round(median_time_between_trades_sec, 2) if not pd.isna(median_time_between_trades_sec) else 0.0,
            'capital_invested_usd': round(capital_invested_usd, 2),
            'profitable_share': round(profitable_share, 4),
            'weighted_roi_float': round(weighted_roi_float, 2),
            'weighted_roi_frac': round(weighted_roi_frac, 4),
            'is_promising': is_promising
        })
    
    return pd.DataFrame(wallet_stats)

def extract_wallet_transactions():
    """Extract wallet transactions from the file"""
    
    print("="*80)
    print("EXTRACT WALLETS WITH STATISTICS")
    print("="*80)
    
    print(f"\nLoading transactions from: {TRANSACTIONS_FILE}")
    
    try:
        df = pd.read_csv(TRANSACTIONS_FILE)
        print(f"✓ Loaded {len(df):,} transactions")
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return
    
    print(f"\nExtracting transaction details...")
    
    transactions = []
    processed = 0
    errors = 0
    
    # Check if we have nested format
    has_nested = 'trade' in df.columns and isinstance(df['trade'].iloc[0], str)
    
    if has_nested:
        print(f"  Detected nested data format")
        
        # Parse timestamp from block if needed
        if 'timestamp' not in df.columns and 'block' in df.columns:
            print(f"  Extracting timestamp from block column...")
            
            def extract_time_from_block(block_str):
                if pd.isna(block_str):
                    return None
                try:
                    match = re.search(r'time=([^,}]+)', str(block_str))
                    if match:
                        time_str = match.group(1)
                        return pd.to_datetime(time_str)
                    return None
                except:
                    return None
            
            df['timestamp'] = df['block'].apply(extract_time_from_block)
            df = df.dropna(subset=['timestamp'])
        
        for idx, row in df.iterrows():
            processed += 1
            
            if processed % 1000 == 0:
                print(f"    Processed {processed:,}/{len(df):,}...")
            
            # Extract wallet
            wallet = parse_nested_field(row['trade'], 'buy.account.address') if row['trade_type'] == 'buy' else parse_nested_field(row['trade'], 'sell.account.address')
            
            if not wallet:
                errors += 1
                continue
            
            # Extract mint
            mint = parse_nested_field(row['trade'], 'buy.currency.mintaddress') if row['trade_type'] == 'buy' else parse_nested_field(row['trade'], 'sell.currency.mintaddress')
            
            if not mint:
                errors += 1
                continue
            
            # Extract price
            price_str = parse_nested_field(row['trade'], 'buy.priceinusd') if row['trade_type'] == 'buy' else parse_nested_field(row['trade'], 'sell.priceinusd')
            
            if not price_str:
                errors += 1
                continue
            
            try:
                price = float(price_str)
                if price <= 0:
                    errors += 1
                    continue
            except:
                errors += 1
                continue
            
            transactions.append({
                'wallet': wallet,
                'mint': mint,
                'trade_type': row['trade_type'],
                'price_usd': price,
                'timestamp': row['timestamp']
            })
    
    else:
        print(f"  Using flat CSV format")
        # Handle flat CSV format
        for idx, row in df.iterrows():
            processed += 1
            
            if processed % 1000 == 0:
                print(f"    Processed {processed:,}/{len(df):,}...")
            
            transactions.append({
                'wallet': row.get('wallet_address') or row.get('wallet'),
                'mint': row.get('mint_address') or row.get('mint'),
                'trade_type': row.get('trade_type') or row.get('type'),
                'price_usd': row.get('price_usd') or row.get('price'),
                'timestamp': row.get('timestamp')
            })
    
    print(f"\n✓ Extraction complete!")
    print(f"  Processed: {processed:,} transactions")
    print(f"  Valid: {len(transactions):,}")
    print(f"  Errors: {errors:,}")
    
    if len(transactions) == 0:
        print(f"\n❌ No transactions extracted!")
        return
    
    # Convert to DataFrame
    txns_df = pd.DataFrame(transactions)
    
    # Convert timestamp
    if 'timestamp' in txns_df.columns:
        txns_df['timestamp'] = pd.to_datetime(txns_df['timestamp'])
    
    print(f"\n  Unique wallets: {txns_df['wallet'].nunique():,}")
    print(f"  Unique tokens: {txns_df['mint'].nunique():,}")
    print(f"  Buy transactions: {len(txns_df[txns_df['trade_type'] == 'buy']):,}")
    print(f"  Sell transactions: {len(txns_df[txns_df['trade_type'] == 'sell']):,}")
    
    # Calculate statistics
    wallet_stats_df = calculate_wallet_statistics(txns_df)
    
    # Sort by ROI descending
    wallet_stats_df = wallet_stats_df.sort_values('roi_percent', ascending=False)
    
    # Save to CSV
    wallet_stats_df.to_csv(OUTPUT_FILE, index=False)
    print(f"\n✓ Saved {len(wallet_stats_df):,} wallets with statistics to: {OUTPUT_FILE}")
    
    # Summary statistics
    promising_count = wallet_stats_df['is_promising'].sum()
    print(f"\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    print(f"Total Wallets: {len(wallet_stats_df):,}")
    print(f"Promising Wallets: {promising_count:,} ({promising_count/len(wallet_stats_df)*100:.1f}%)")
    print(f"\nTop 10 Wallets by ROI:")
    print(wallet_stats_df[['wallet_address', 'num_trades', 'roi_percent', 'profitable_share']].head(10).to_string(index=False))
    
    print(f"\nCriteria for 'Promising':")
    print(f"  - Minimum {MIN_TRADES_FOR_PROMISING} trades")
    print(f"  - Minimum {MIN_ROI_FOR_PROMISING}% ROI")
    print(f"  - Minimum {MIN_WIN_RATE_FOR_PROMISING*100}% win rate")
    
    print(f"\n✅ Done! Use this file in your backtest:")
    print(f"   PROMISING_WALLETS_FILE = '{OUTPUT_FILE}'")

# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    extract_wallet_transactions()