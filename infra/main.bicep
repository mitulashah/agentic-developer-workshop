targetScope = 'subscription'

@minLength(1)
@maxLength(40)
param environmentName string
@minLength(1)
param location string
param aiServicesLocation string = ''
param foundryProjectId string
param modelDeploymentName string
param llmEndpoint string = ''
@allowed(['key', 'entra'])
param llmAuth string = 'entra'
@description('Optional extraction resources for the local contracts client, not UI hosting.')
param deployContracts bool = false
param principalId string = ''
@allowed(['User', 'Group', 'ServicePrincipal'])
param principalType string = 'User'

var tags = { 'azd-env-name': environmentName }
var token = toLower(uniqueString(subscription().id, environmentName, location))
var projectSegments = split(foundryProjectId, '/')
var accountName = projectSegments[8]
var projectName = projectSegments[10]

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = if (deployContracts) {
  name: 'rg-${environmentName}-extraction'
  location: location
  tags: tags
}

module extraction 'modules/extraction.bicep' = if (deployContracts) {
  name: 'extraction'
  scope: rg!
  params: {
    location: empty(aiServicesLocation) ? location : aiServicesLocation
    tags: tags
    token: token
    identityPrincipalId: ''
    principalId: principalId
    principalType: principalType
  }
}

output LLM_ENDPOINT string = empty(llmEndpoint) ? 'https://${accountName}.openai.azure.com/openai/v1/' : llmEndpoint
output LLM_MODEL string = modelDeploymentName
output LLM_AUTH string = llmAuth
output FOUNDRY_PROJECT_ENDPOINT string = 'https://${accountName}.services.ai.azure.com/api/projects/${projectName}'
output FOUNDRY_AGENT_NAME string = 'research-agent'
output CONTRACTS_AGENT_MODEL string = modelDeploymentName
output FINANCE_AGENT_MODEL string = modelDeploymentName
output DOCUMENTINTELLIGENCE_ENDPOINT string = deployContracts ? extraction!.outputs.documentIntelligenceEndpoint : ''
output CONTENTUNDERSTANDING_ENDPOINT string = deployContracts ? extraction!.outputs.contentUnderstandingEndpoint : ''
