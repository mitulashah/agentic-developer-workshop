param location string
param tags object
param token string
param identityPrincipalId string
param principalId string
param principalType string

var cognitiveServicesUserRole = 'a97b65f3-24c7-4388-baec-2e87135dc908'

resource documentIntelligence 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'di-lab-${token}'
  location: location
  tags: tags
  kind: 'FormRecognizer'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: 'di-lab-${token}'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource contentUnderstanding 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'cu-lab-${token}'
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'cu-lab-${token}'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource appOnDocumentIntelligence 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(identityPrincipalId)) {
  name: guid(documentIntelligence.id, identityPrincipalId, cognitiveServicesUserRole)
  scope: documentIntelligence
  properties: {
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

resource appOnContentUnderstanding 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(identityPrincipalId)) {
  name: guid(contentUnderstanding.id, identityPrincipalId, cognitiveServicesUserRole)
  scope: contentUnderstanding
  properties: {
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

resource userOnDocumentIntelligence 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(documentIntelligence.id, principalId, cognitiveServicesUserRole)
  scope: documentIntelligence
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

resource userOnContentUnderstanding 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(contentUnderstanding.id, principalId, cognitiveServicesUserRole)
  scope: contentUnderstanding
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
  }
}

output documentIntelligenceEndpoint string = documentIntelligence.properties.endpoint
output contentUnderstandingEndpoint string = 'https://cu-lab-${token}.services.ai.azure.com/'
