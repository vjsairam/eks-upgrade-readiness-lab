# Infrastructure review from the inference case study

The Terraform default in the [inference lab at a35a81f](https://github.com/vjsairam/ai-inference-cost-optimization/blob/a35a81f/infra/terraform/aws/variables.tf#L65-L72) is 1.34. Its [historical cost file](https://github.com/vjsairam/ai-inference-cost-optimization/blob/a35a81f/config/cost.example.yaml) uses $0.10 per cluster-hour, dated August 17, 2026. Preserve that file for historical results.

As of December 20, a new run using 1.34 in extended support would incur $0.60 per cluster-hour, an extra $1.50 for a three-hour lab. The $360 monthly premium applies only to 720 continuously billed hours. No running AWS cluster or recurring bill is inferred from the Terraform default.

For a new build, evaluate a supported version against the GPU stack. For an existing 1.34 cluster, evaluate 1.35 first, then 1.36. The local checkout demo passed all three minors. It does not cover the inference project's GPU device plug-in, KEDA, EBS, observability or serving dependencies. Keep a live upgrade on hold pending those checks.
