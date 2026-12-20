# Upgrade review and recovery

1. Record the owner, region, inventory date and support policy. Check the actual version, managed node groups and add-ons. Supplement the collector with self-managed nodes, Fargate, third-party operators and workload dependencies. Confirm insight freshness.
2. Select the next minor. Render the deployed Helm values against the target, review removed APIs and run server-side dry runs on staging. Validate disruption budgets, storage restores, identity, network policy and observability.
3. Rehearse one low-risk workload. Capture latency, error rates, response correctness and data integrity before and after the change. Set acceptance thresholds with the application owner. Stop for missing evidence or a regression.
4. Save the known-good release, backup identifiers and recovery owner before a change window. Use a staged cutover. Repeat validation for each application and node group before expanding.
5. For an application regression, restore the verified application release if compatible. The lab uses revision 1 only because the namespace starts empty. For a control-plane issue, check the actual AWS rollback eligibility and window immediately. Older versions in extended support require the appropriate policy. Avoid incompatible feature changes during the window. Keep a parallel-cluster migration and tested data restoration plan available.
6. Reconcile actual billed support hours after the migration. Deduct overlap and engineering costs before reporting net savings.

The simulation marks control-plane recovery unverified unless supplied with a previous version, timezone-aware completion time, change type and feature review. It rejects a second minor step, an expired seven-day window, incompatible features and automatic end-of-extended-support upgrades. A positive result still requires AWS validation. See [AWS upgrade guidance](https://docs.aws.amazon.com/eks/latest/userguide/update-cluster.html).

## Local cleanup

A failed command stops the script. The trap deletes the random upgrade cluster and kubeconfig. After a hard interruption, match the name and the isolated kubeconfig in the run log to the output of `.local/bin/kind get clusters`. Use `.local/bin/kind delete cluster --name NAME --kubeconfig PATH` for that run only. Treat incomplete evidence directories as failed experiments.
