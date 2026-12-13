---
title: Chunking strategies for RAG
keywords: [chunking, rag, document splitting, retrieval]
---
# Chunking strategies for RAG

Chunking is the step that splits your documents into pieces small enough to embed and retrieve, and it decides how much useful context a retrieval augmented generation system can find.

## Fixed-size chunks

The simplest approach cuts text every few hundred tokens with a small overlap. It is fast and predictable, but it can split a sentence or a table in half and lose the meaning.

## Structure-aware chunks

Splitting on headings and paragraphs keeps each idea together, so the retrieved text reads naturally. In 2022, 70% of surveyed teams still used fixed-size chunks, but most have since moved on.

## How to choose

Start with structure-aware chunks of 200 to 400 words, measure answer quality on real questions, then adjust the size and overlap before changing anything else.
