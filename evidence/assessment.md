# EKS upgrade assessment

As of 2026-12-20T00:00:00+00:00. Holding today's support tier constant for 720 hours adds USD 360.00 above standard pricing across known clusters. Unpriced clusters: 0. This is exposure before migration costs.

| Cluster | Current | Standard ends | Target | Premium USD | Decision |
|---|---|---|---|---:|---|
| lab-1-34-example | 1.34 | 2026-12-02 | 1.35 | 360.00 | HOLD |
| synthetic-checkout | 1.35 | 2027-03-27 | 1.36 | 0.00 | STAGING REVIEW |

## lab-1-34-example

Current rollback assessment: unverified

- review upgrade insights
- validate or upgrade vpc-cni
- target application test required
- recovery rehearsal required

## synthetic-checkout

Current rollback assessment: verify with AWS before rollback

Proceed to staging review. Obtain change approval before production.
