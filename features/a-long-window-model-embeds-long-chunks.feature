# Source: specs/114-windows-installer/spec.md
Feature: A long-window model embeds long chunks

  # TODO FR-101: the score of EmbeddingGemma 2 against potion on the full HSVH
  # reference set is a measurement posted on #114, not a scenario.

  Background:
    Given the "huggingface:onnx-community/embeddinggemma-2-ONNX" model with a stubbed graph

  @FR-097
  Scenario: Passages and queries get the prompts the model was trained with
    When the passage "soil carbon" is embedded
    And the query "soil carbon" is embedded
    Then the graph read "title: none | text: soil carbon"
    And the graph read "task: search result | query: soil carbon"

  @FR-098
  Scenario: A long text is cut at 2,048 tokens
    Then the tokenizer cuts at 2048 tokens

  @FR-098
  Scenario: Vectors are cut to 256 values at unit length
    When the passage "soil carbon" is embedded
    Then the vector has 256 values
    And the vector has unit length

  @FR-099
  Scenario: Image, video and audio inputs are fed empty
    When the passage "soil carbon" is embedded
    Then the graph got empty "image_features", "video_features" and "audio_features"
    And the vector comes from "sentence_embedding"

  @FR-100
  Scenario: Many chunks go in batches of 8
    When 20 passages are embedded
    Then the graph ran 3 times with at most 8 texts
