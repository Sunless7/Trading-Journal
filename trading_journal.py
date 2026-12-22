import json
from functions import ask_yes_no, calculate_win_rate, calculate_total_pnl, count_trades, show_header, show_trades, ask_int, ask_float, calculate_average_win , calculate_average_loss, calculate_profit_factor, ask_date



reset = ask_yes_no("Do you want to reset your journal? (yes/no): ")

if reset == "yes":
    trades_list = []

    with open("trades.json", "w") as file:
        json.dump(trades_list, file, indent=4)

    print("Trading journal has been reset.")


trades = ask_int("Enter number of trades: ")

try:
    with open("trades.json", "r") as file:
        trades_list = json.load(file)
except FileNotFoundError:
    trades_list = []

for i in range(trades):
    symbol = input("Which symbol did you trade?: ")
    result = ask_float("What was P&L?: ")
    strategy = input("What strategy did you use?: ")
    date = ask_date("What date did you trade? (YYYY-MM-DD): ")
    
    storage = {
    "symbol": symbol,
    "pnl": result,
    "strategy": strategy,
    "date": date}
    
    print("")
    
    trades_list.append(storage)

show_trades(trades_list)

print("")

total_trades = len(trades_list)

winning_trades,losing_trades = count_trades(trades_list)

total_pnl = calculate_total_pnl(trades_list)

win_rate = calculate_win_rate(winning_trades,total_trades)

average_win = calculate_average_win(trades_list)

average_loss = calculate_average_loss(trades_list)

profit_factor = calculate_profit_factor(trades_list)

with open("trades.json", "w") as file:
    json.dump(trades_list, file, indent=4)

show_header()

print("")

print(f"Total P&L: ${total_pnl:+.2f}")
print(f"Win Rate: {win_rate:.1f}%")
print(f"Average Win: ${average_win:.2f}")

if average_loss < 0:
    print(f"Average Loss: -${abs(average_loss):.2f}")
else:
    print('Average Loss: $0.00')

if profit_factor is not None:
    print(f"Profit Factor: {profit_factor:.2f}")
else:
    print("Profit Factor: N/A")

print("")

print("Winning Trades: " + str(winning_trades))
print("Losing Trades: " + str(losing_trades))
print("Total Trades: " + str(total_trades))

print("")

