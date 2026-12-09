# Source: specs/114-windows-installer/spec.md
Feature: A missing model fails at once, with a clear message

  # TODO FR-094: the installed product defaults to its bundled model folder and
  # to the offline mode; the release workflow of the MSI checks it on Windows.

  @FR-092
  Scenario: Both local backends read the model folder
    Given a model folder
    And the offline mode is on
    When the "local:minishlab/potion-multilingual-128M" model is loaded
    And the "huggingface:onnx-community/embeddinggemma-2-ONNX" model is loaded
    Then each model was looked for in the model folder only
    And no network connection was attempted

  @FR-093
  Scenario: A model absent from the folder fails at once, naming the model and the folder
    Given an empty model folder
    And the offline mode is on
    When duckdb-vectors runs "search hello"
    Then it exits with status 1 in under 5 seconds
    And the output says "is not in the model folder"
    And the output names the model folder
    And the output says "fetch-models"

  @FR-093
  Scenario: A partial download names the missing file
    Given a model folder that holds the tokenizer of "huggingface:onnx-community/embeddinggemma-2-ONNX" but not its ONNX file
    And the offline mode is on
    When the "huggingface:onnx-community/embeddinggemma-2-ONNX" model is loaded
    Then it fails with "missing: model_quantized.onnx"
