# Runbook

## Search is slow

A search asks the vector index for the nearest passages, then the retrieval
merges them with the keyword ranking. When a query is slow, look at the ranking
first: the retrieval of passages from the index is fast, and the ranking of too
many passages is not.

## Deploy the service again

Build the container image, push the image to the registry, then deploy the
container to the cluster. The deployment pulls the image from the registry and
replaces each container, one after the other.
