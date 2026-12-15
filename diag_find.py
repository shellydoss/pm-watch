"""Cloud dry run of the tracker: prints what it would record, sends no alerts, saves nothing."""
import track_bets as T
T.main(["--no-alert"])
print(T.scorecard_from("data"))
print("DRYRUN OK")
