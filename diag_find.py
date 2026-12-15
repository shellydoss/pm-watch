"""Cloud dry run of the bet tracker: settles and prices every logged pick, prints the scorecard, sends no alerts and saves nothing."""
import track_bets as T
T.main(["--no-alert"])
print(T.scorecard_from("data"))
