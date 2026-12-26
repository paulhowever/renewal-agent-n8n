UPDATE agent.offers SET status = $2 WHERE offer_id = $1 AND status = 'open' RETURNING offer_id
