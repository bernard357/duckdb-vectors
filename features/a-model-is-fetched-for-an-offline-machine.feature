# Source: specs/114-windows-installer/spec.md
Feature: A model is fetched on a connected machine for an offline one

  @FR-095
  Scenario: fetch-models fills a folder and says what it wrote
    Given downloads that write stub files
    When duckdb-vectors runs "fetch-models local:minishlab/potion-multilingual-128M --to models"
    Then it exits with status 0
    And the output lists the files written and their size
    And the folder "models" holds the files

  @FR-096
  Scenario: A model with a named ONNX file downloads only that file
    Given downloads that write stub files
    When duckdb-vectors runs "fetch-models huggingface:onnx-community/embeddinggemma-2-ONNX --to models"
    Then it exits with status 0
    And the download asked for "onnx/model_quantized.onnx" and its data
    And the download did not ask for "onnx/*"

  @FR-095
  Scenario: A model already in the folder is not downloaded again
    Given downloads that write stub files
    When duckdb-vectors runs "fetch-models local:minishlab/potion-multilingual-128M --to models"
    And duckdb-vectors runs "fetch-models local:minishlab/potion-multilingual-128M --to models"
    Then the second run wrote no file

  @FR-095
  Scenario: A model that runs nowhere locally has nothing to fetch
    When duckdb-vectors runs "fetch-models hashing --to models"
    Then it exits with status 1
    And the output says "nothing to fetch"
