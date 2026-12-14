WITH ranked AS (
    SELECT c.book_id, count(*) AS issued
    FROM loans AS l JOIN copies AS c ON c.id = l.copy_id
    GROUP BY c.book_id
    ORDER BY issued DESC, c.book_id
    LIMIT 10
), totals AS (
    SELECT count(*) FILTER (WHERE returned_on IS NULL) AS on_hands,
           count(*) FILTER (WHERE returned_on IS NULL AND due_on < CURRENT_DATE) AS overdue
    FROM loans
)
SELECT totals.*,
       COALESCE((
           SELECT json_agg(json_build_object('id', b.id, 'title', b.title, 'issued', r.issued)
                           ORDER BY r.issued DESC, b.id)
           FROM ranked AS r JOIN books AS b ON b.id = r.book_id
       ), '[]'::json) AS top_books
FROM totals
