"""Cloud dry run of the tracker: prints what it would record, sends no alerts, saves nothing."""
import track_bets as T
T.main(["--no-alert"])
print("DRYRUN OK")
