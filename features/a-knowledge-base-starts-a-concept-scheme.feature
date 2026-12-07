# Source: specs/109-skos-concepts/spec.md
Feature: A knowledge base starts a concept scheme

  @FR-016 @FR-017
  Scenario: assess-skos writes the scheme, its policy and the manifest key
    Given a knowledge base with a manifest and no scheme
    When assess-skos writes a blank scheme
    Then ".skos.ttl" and ".skos.yaml" are at the root of the knowledge base
    And the manifest sets the scheme to ".skos.ttl"
    And the scheme parses

  @FR-016
  Scenario: assess-skos refuses to overwrite a scheme
    Given a knowledge base with a manifest and no scheme
    And the file ".skos.yaml" exists
    When assess-skos writes a blank scheme
    Then it fails and changes no file

  @FR-018
  Scenario: A flag wins over the environment and the manifest
    Given a manifest whose scheme is "manifest.ttl"
    And the environment sets the scheme to "env.ttl"
    When the settings resolve with the scheme flag "flag.ttl"
    Then the scheme is "flag.ttl"

  @FR-018
  Scenario: A manifest path is relative to the manifest folder
    Given a manifest whose scheme is "manifest.ttl"
    When the settings resolve
    Then the scheme is "manifest.ttl" in the manifest folder

  @FR-019
  Scenario: Neither the scheme nor its policy is indexed
    Given the knowledge base "fixtures/skos"
    When the knowledge base is indexed
    Then no chunk comes from ".skos.ttl" or ".skos.yaml"
