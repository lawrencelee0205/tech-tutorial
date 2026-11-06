-- Compares each view with the answer worked out by hand from setup.sql.
DO $$
DECLARE
    got text;
BEGIN
    SELECT string_agg(format('%s:%s:%s', customer_id, name, paid_orders), ', ' ORDER BY customer_id)
    INTO got FROM customer_paid_orders;
    IF got IS DISTINCT FROM '1:Ada:2, 2:Linus:2, 3:Grace:0, 4:Ken:0' THEN
        RAISE EXCEPTION 'FAIL: customer_paid_orders (customer_id:name:paid_orders) expected "1:Ada:2, 2:Linus:2, 3:Grace:0, 4:Ken:0", got "%". Customers without paid orders must appear with 0.', got;
    END IF;

    SELECT string_agg(format('%s:%s', category, revenue_cents), ', ' ORDER BY category)
    INTO got FROM category_revenue;
    IF got IS DISTINCT FROM 'hardware:11000, software:24000' THEN
        RAISE EXCEPTION 'FAIL: category_revenue (category:revenue_cents) expected "hardware:11000, software:24000", got "%". Paid orders only, categories >= 10000 only.', got;
    END IF;

    SELECT string_agg(format('%s/%s/%s/%s/%s', customer_id, order_id, total_cents, order_number, running_total_cents),
                      ', ' ORDER BY customer_id, order_number)
    INTO got FROM paid_order_history;
    IF got IS DISTINCT FROM '1/1/9000/1/9000, 1/2/12000/2/21000, 2/4/5000/1/5000, 2/6/12600/2/17600' THEN
        RAISE EXCEPTION 'FAIL: paid_order_history (customer_id/order_id/total_cents/order_number/running_total_cents) expected "1/1/9000/1/9000, 1/2/12000/2/21000, 2/4/5000/1/5000, 2/6/12600/2/17600", got "%"', got;
    END IF;
END $$;
