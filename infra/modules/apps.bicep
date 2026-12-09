param location string
param aiServicesLocation string
param tags object
param token string
param foundryProjectEndpoint string
param modelDeploymentName string
param deployResearch bool
param deployContracts bool
param deployFinance bool
param researchUiExists bool = false
param contractsUiExists bool = false
param financeUiExists bool = false
param principalId string
param principalType string
param foundryAgentName string = 'research-agent'

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-lab-${token}'
  location: location
  tags: tags
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-lab-${token}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-lab-${token}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
    DisableLocalAuth: false
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'crlab${token}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false
  }
}

resource registryPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, acrPullRole)
  scope: registry
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: 'cae-lab-${token}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

module extraction 'extraction.bicep' = if (deployContracts) {
  name: 'extraction'
  params: {
    location: aiServicesLocation
    tags: tags
    token: token
    identityPrincipalId: identity.properties.principalId
    principalId: principalId
    principalType: principalType
  }
}

var commonEnv = [
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsights.properties.ConnectionString }
]

var researchEnv = concat(commonEnv, [
  { name: 'RESEARCH_AGENT_MODE', value: 'hosted' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'FOUNDRY_AGENT_NAME', value: foundryAgentName }
])

var contractsEnv = concat(commonEnv, [
  { name: 'CONTRACTS_EXTRACTOR', value: 'local' }
  { name: 'DOCUMENTINTELLIGENCE_ENDPOINT', value: deployContracts ? extraction!.outputs.documentIntelligenceEndpoint : '' }
  { name: 'CONTENTUNDERSTANDING_ENDPOINT', value: deployContracts ? extraction!.outputs.contentUnderstandingEndpoint : '' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'CONTRACTS_AGENT_MODEL', value: modelDeploymentName }
])

var financeEnv = concat(commonEnv, [
  { name: 'FINANCE_SOURCE', value: 'excel' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'FINANCE_AGENT_MODEL', value: modelDeploymentName }
])

module researchApp 'container-app.bicep' = if (deployResearch) {
  name: 'research-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-research-${token}'
    serviceName: 'research-ui'
    exists: researchUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: researchEnv
  }
}

module contractsApp 'container-app.bicep' = if (deployContracts) {
  name: 'contracts-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-contracts-${token}'
    serviceName: 'contracts-ui'
    exists: contractsUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: contractsEnv
  }
}

module financeApp 'container-app.bicep' = if (deployFinance) {
  name: 'finance-ui'
  dependsOn: [registryPull]
  params: {
    name: 'ca-finance-${token}'
    serviceName: 'finance-ui'
    exists: financeUiExists
    location: location
    tags: tags
    environmentId: environment.id
    identityId: identity.id
    registryServer: registry.properties.loginServer
    env: financeEnv
  }
}

output identityPrincipalId string = identity.properties.principalId
output identityClientId string = identity.properties.clientId
output registryEndpoint string = registry.properties.loginServer
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output documentIntelligenceEndpoint string = deployContracts ? extraction!.outputs.documentIntelligenceEndpoint : ''
output contentUnderstandingEndpoint string = deployContracts ? extraction!.outputs.contentUnderstandingEndpoint : ''
output researchUrl string = deployResearch ? researchApp!.outputs.url : ''
output contractsUrl string = deployContracts ? contractsApp!.outputs.url : ''
output financeUrl string = deployFinance ? financeApp!.outputs.url : ''
