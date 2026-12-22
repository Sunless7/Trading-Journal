from datetime import datetime


def calculate_win_rate(winning_trades,total_trades): # Calculates the win rate based on the number of winning trades and total
    if total_trades > 0:
        return (winning_trades / total_trades) * 100
    else:
        return 0 

def calculate_total_pnl(trades_list): # Calculates the total P&L based on the trades in the trades_list
    total_pnl = 0
    for trade in trades_list:
        pnl = trade["pnl"]
        total_pnl += pnl
    return total_pnl

def count_trades(trades_list): # Counts the number of winning and losing trades based on the trades in the trades_list
    winning_trades = 0
    losing_trades = 0
    for trade in trades_list:
        pnl = trade["pnl"]
        if pnl > 0:
            winning_trades += 1
        elif pnl < 0:
            losing_trades += 1

    return winning_trades,losing_trades

def show_header(): # Displays the header for the trading summary
    print('-------------------------')
    print('     Trading Summary     ')
    print('-------------------------')

def show_trades(trades_list): # Prints every trade in the journal
    for i, trade in enumerate(trades_list, start=1):
        print(f"----- Trade {i} -----")
        print(f"Symbol: {trade['symbol']}")
        print(f"P&L: ${trade['pnl']:+.2f}")
        print(f"Strategy: {trade['strategy']}")
        print(f"Date: {trade['date']}")
        print("")

def ask_int(question): # Keeps asking until you type a whole number, 0 or higher
    while True:
        try:
            number = int(input(question))
            if number >= 0:
                return number
        except ValueError:
            pass
        print("Please enter a whole number, like 2.")

def ask_float(question): # Keeps asking until you type a number
    while True:
        try:
            return float(input(question))
        except ValueError:
            print("Please enter a number, like 50 or -25.5")

def ask_yes_no(question): # Keeps asking until you type yes or no
    while True:
        answer = input(question).lower().strip()
        if answer in ["yes", "no"]:
            return answer
        print("Please enter 'yes' or 'no'.")

def calculate_average_win(trades_list): # Calculates the average winning trade based on the trades in the trades_list
    total_winning_trades = 0
    total_winning_pnl = 0

    for trade in trades_list:
        pnl = trade["pnl"]
        if pnl > 0:
            total_winning_trades += 1
            total_winning_pnl += pnl

    if total_winning_trades > 0:
        return total_winning_pnl / total_winning_trades
    else:
        return 0

def calculate_average_loss(trades_list): # Calculates the average losing trade based on the trades in the trades_list
    total_losing_trades = 0
    total_losing_pnl = 0

    for trade in trades_list:
        pnl = trade["pnl"]
        if pnl < 0:
            total_losing_trades += 1
            total_losing_pnl += pnl

    if total_losing_trades > 0:
        return total_losing_pnl / total_losing_trades
    else:
        return 0

def calculate_profit_factor(trades_list): # Calculates the profit factor based on the trades in the trades_list
    total_winning_pnl = 0
    total_losing_pnl = 0

    for trade in trades_list:
        pnl = trade["pnl"]
        if pnl > 0:
            total_winning_pnl += pnl
        elif pnl < 0:
            total_losing_pnl += abs(pnl)
       
    if total_losing_pnl > 0:
        return total_winning_pnl / total_losing_pnl
    elif total_winning_pnl > 0:
        return float('inf')  # Return infinity if there are winning trades but no losing trades
    else:
        return None
    
def ask_date(question): # Keeps asking until you type a date in the format YYYY-MM-DD
    while True:
        date_str = input(question).strip()
        try:
            parsed_date = datetime.strptime(date_str, "%Y-%m-%d")
            return parsed_date.strftime("%Y-%m-%d")  # Return the date padded to YYYY-MM-DD
        except ValueError:
            print("Please enter a date in the format YYYY-MM-DD.")