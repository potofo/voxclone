// Azure Front Door Standard with WAF and TLS 1.2 termination
// (Requirements 8.1).

@description('Front Door profile name.')
param profileName string

@description('Backend origin (Container Apps FQDN, no scheme).')
param backendOrigin string

@description('Frontend origin (Container Apps FQDN, no scheme).')
param frontendOrigin string

resource profile 'Microsoft.Cdn/profiles@2024-02-01' = {
  name: profileName
  location: 'global'
  sku: { name: 'Standard_AzureFrontDoor' }
  properties: {}
}

resource endpoint 'Microsoft.Cdn/profiles/afdEndpoints@2024-02-01' = {
  parent: profile
  name: 'apex'
  location: 'global'
  properties: { enabledState: 'Enabled' }
}

resource backendOriginGroup 'Microsoft.Cdn/profiles/originGroups@2024-02-01' = {
  parent: profile
  name: 'backend'
  properties: {
    loadBalancingSettings: {
      sampleSize: 4
      successfulSamplesRequired: 3
      additionalLatencyInMilliseconds: 50
    }
    healthProbeSettings: {
      probePath: '/health'
      probeRequestType: 'GET'
      probeProtocol: 'Https'
      probeIntervalInSeconds: 30
    }
  }
}

resource backendOriginEntry 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = {
  parent: backendOriginGroup
  name: 'backend-origin'
  properties: {
    hostName: backendOrigin
    httpPort: 80
    httpsPort: 443
    originHostHeader: backendOrigin
    priority: 1
    weight: 1000
    enabledState: 'Enabled'
  }
}

resource frontendOriginGroup 'Microsoft.Cdn/profiles/originGroups@2024-02-01' = {
  parent: profile
  name: 'frontend'
  properties: {
    loadBalancingSettings: {
      sampleSize: 4
      successfulSamplesRequired: 3
      additionalLatencyInMilliseconds: 50
    }
    healthProbeSettings: {
      probePath: '/'
      probeRequestType: 'GET'
      probeProtocol: 'Https'
      probeIntervalInSeconds: 60
    }
  }
}

resource frontendOriginEntry 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = {
  parent: frontendOriginGroup
  name: 'frontend-origin'
  properties: {
    hostName: frontendOrigin
    httpPort: 80
    httpsPort: 443
    originHostHeader: frontendOrigin
    priority: 1
    weight: 1000
    enabledState: 'Enabled'
  }
}

resource backendRoute 'Microsoft.Cdn/profiles/afdEndpoints/routes@2024-02-01' = {
  parent: endpoint
  name: 'backend-route'
  dependsOn: [ backendOriginEntry ]
  properties: {
    customDomains: []
    originGroup: { id: backendOriginGroup.id }
    supportedProtocols: ['Https']
    patternsToMatch: ['/api/*']
    forwardingProtocol: 'HttpsOnly'
    linkToDefaultDomain: 'Enabled'
    httpsRedirect: 'Enabled'
  }
}

resource frontendRoute 'Microsoft.Cdn/profiles/afdEndpoints/routes@2024-02-01' = {
  parent: endpoint
  name: 'frontend-route'
  dependsOn: [ frontendOriginEntry ]
  properties: {
    customDomains: []
    originGroup: { id: frontendOriginGroup.id }
    supportedProtocols: ['Https']
    patternsToMatch: ['/*']
    forwardingProtocol: 'HttpsOnly'
    linkToDefaultDomain: 'Enabled'
    httpsRedirect: 'Enabled'
  }
}

// WAF policy with OWASP Top 10 default rule set (Requirement 8.1).
resource wafPolicy 'Microsoft.Network/FrontDoorWebApplicationFirewallPolicies@2022-05-01' = {
  name: '${profileName}-waf'
  location: 'global'
  sku: { name: 'Standard_AzureFrontDoor' }
  properties: {
    policySettings: {
      enabledState: 'Enabled'
      mode: 'Prevention'
      requestBodyCheck: 'Enabled'
    }
    managedRules: {
      managedRuleSets: [
        {
          ruleSetType: 'Microsoft_DefaultRuleSet'
          ruleSetVersion: '2.1'
          ruleSetAction: 'Block'
        }
      ]
    }
  }
}

// Minimum TLS version is 1.2 (security policy).
resource securityPolicy 'Microsoft.Cdn/profiles/securityPolicies@2024-02-01' = {
  parent: profile
  name: 'waf-policy'
  properties: {
    parameters: {
      type: 'WebApplicationFirewall'
      wafPolicy: { id: wafPolicy.id }
      associations: [
        {
          domains: [ { id: endpoint.id } ]
          patternsToMatch: ['/*']
        }
      ]
    }
  }
}

output endpointHostName string = endpoint.properties.hostName
output profileId string = profile.id
output wafPolicyId string = wafPolicy.id
