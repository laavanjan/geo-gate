---
title: Choosing an embedding model
keywords: [embedding model, embeddings, semantic search, similarity]
---
# Choosing an embedding model

An embedding model turns text into numbers so that similar meanings end up close together, which is what makes semantic search and similarity matching work at all.

## What to compare

Look at retrieval quality on your own content, vector size, cost per million tokens and how well the model handles your languages. A smaller vector is cheaper to store and faster to search.

## Hosted or local

Hosted models are easy to start with, while a local open-source model keeps data in house and removes per-request cost. Test both on a sample of real queries before you commit.

## Changing models later

Vectors from different models cannot be compared, so switching means re-embedding every document. Store the model name alongside each vector so you always know which one produced it.
