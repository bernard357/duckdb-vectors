-- Documents with no title: every chunk loses the name of its page.
SELECT source, chunks
FROM kb_documents
WHERE coalesce(document_title, '') = ''
ORDER BY source;
