"""Agent Recovery Bench. The core has no optional framework imports."""
VERSIONS = dict(implementation='1.0.0rc3', report_schema='1.0.0',
                dataset='1.0.0', scoring='1.0.0')

# Accept only the four complete, compatible version bundles. Preserve the
# supplied bundle when checking saved reports and hashed experiment plans.
SUPPORTED_VERSIONS = (VERSIONS, {**VERSIONS, 'implementation': '1.0.0rc2'},
                      {**VERSIONS, 'implementation': '1.0.0rc1'},
                      {**VERSIONS, 'implementation': '0.4.1'})
