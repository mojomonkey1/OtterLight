# Running OtterLight against your AWS organization

Milestone 2 reads your org through services you may already run org-wide, so it needs
**one read-only role in one account** and nothing in member accounts.

## 1. Pick where OtterLight runs

Use the organization's management account, or (better) a security tooling account that
is the **delegated administrator** for AWS Organizations, Security Hub and AWS Config.

What OtterLight reads there:

| Service | Used for | Needed? |
| --- | --- | --- |
| AWS Organizations | Accounts, OUs and their tags (your framework labels) | Yes |
| Security Hub (delegated admin) | Failing controls per account, with related NIST 800-53 requirements | Recommended |
| AWS Config aggregator | Non-compliant rules and resource counts per account | Optional (`--config-aggregator`) |

## 2. Deploy the read-only role

```bash
aws cloudformation deploy \
  --stack-name otterlight-reader \
  --template-file infra/aws/otterlight-reader.yaml \
  --capabilities CAPABILITY_NAMED_IAM
```

The role can read metadata only. It explicitly denies reading S3 objects, secrets,
parameters, DynamoDB items and logs, and the OtterLight code blocks write calls a second
time on its own (`otterlight/adapters/readonly.py`).

To run from your laptop instead of EC2, pass `TrustedPrincipalArn` (your role or user)
and a long random `ExternalId`, then add a profile in `~/.aws/config` that assumes the
role with that external ID.

## 3. Label your accounts and OUs

Labels are ordinary Organizations tags. Put them on an OU to cover every account in it,
and on an account to add to or override what its OU says.

```bash
# Everything in the Government OU follows FedRAMP Rev5 Class C and NIST 800-53
aws organizations tag-resource --resource-id ou-xxxx-xxxxxxxx --tags \
  Key=otterlight-fw-fedramp-rev5-c,Value=in-scope \
  Key=otterlight-fw-nist-800-53-r5,Value=in-scope \
  Key=otterlight-owner,Value=gov-team

# Sandboxes are out of scope on purpose
aws organizations tag-resource --resource-id ou-yyyy-yyyyyyyy --tags \
  Key=otterlight-exclude,Value=true
```

Framework IDs: `nist-800-53-r5`, `hipaa`, `iso27001`, `iso42001`, and
`fedramp-<rev5|20x>-<a|b|c|d>`. Values are `in-scope` or `out-of-scope`.

## 4. Run it

```bash
pip install -e ".[aws]"
otterlight doctor --adapter aws --config-aggregator my-org-aggregator
otterlight scope  --adapter aws
otterlight watch                       # pull the latest framework changes
otterlight impact --adapter aws --config-aggregator my-org-aggregator \
                  --mappings my-mappings.csv --out reports/impact.md
```

`scope` lists every account with its frameworks and why, every **unscoped** account,
and any label problems (unknown framework IDs, legacy labels such as
`otterlight-fw-fedramp-moderate`).
