-- Documents with no title: every chunk loses the name of its page.
SELECT locator, chunks
FROM kb_documents
WHERE coalesce(document_title, '') = ''
ORDER BY locator;
