-- Run before imports on a disposable snapshot and compare after replay.
-- Block rollout for foreign percent-encoded IDs or consumers expecting the old keys.
-- On rollback suspend proxy imports and proposal relinking until compatible readers return.
-- Never infer raw identifiers from underscores or rewrite historical rows.
BEGIN READ ONLY;

WITH links AS (
    SELECT review_item_id, observation_id FROM review_item_observations
    UNION
    SELECT id, observation_id FROM review_items WHERE observation_id IS NOT NULL
)
SELECT count(DISTINCT f.field_id) AS vote_fields,
       count(DISTINCT f.field_id) FILTER (WHERE strpos(f.field_id, '_') > 0) AS with_underscore,
       count(DISTINCT f.field_id) FILTER (WHERE strpos(f.field_id, '%') > 0) AS with_percent,
       count(DISTINCT f.field_id) FILTER (WHERE f.field_id ~ '%[[:xdigit:]]{2}') AS encoded_looking,
       count(DISTINCT r.id) AS linked_reviews,
       count(DISTINCT r.id) FILTER (
           WHERE nullif(r.payload #>> '{proposal,meeting_id}', '') IS NOT NULL
             AND nullif(r.payload #>> '{proposal,proposal_number}', '') IS NOT NULL
       ) AS linked_reviews_with_raw_pair
FROM fields f
LEFT JOIN field_observations o USING (field_id)
LEFT JOIN links l ON l.observation_id = o.id
LEFT JOIN review_items r ON r.id = l.review_item_id
WHERE f.field_id LIKE 'vote:%';

SELECT count(*) AS stored_votes,
       count(*) FILTER (
           WHERE nullif(vote #>> '{proposal,meeting_id}', '') IS NOT NULL
             AND nullif(vote #>> '{proposal,proposal_number}', '') IS NOT NULL
       ) AS stored_votes_with_raw_pair
FROM run_results rr JOIN runs USING (run_id)
CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(rr.result->'votes') = 'array' THEN rr.result->'votes' ELSE '[]' END
) AS vote
WHERE run_type = 'proxy_voting';

COMMIT;
