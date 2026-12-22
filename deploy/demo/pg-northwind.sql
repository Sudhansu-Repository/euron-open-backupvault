-- Northwind Labs orders database for the demo: deterministic, so a restore can be compared
-- row for row. Loaded by the postgres entrypoint on the first start of pg-source.
CREATE TABLE customers (
  id          serial PRIMARY KEY,
  name        text NOT NULL,
  email       text NOT NULL UNIQUE,
  country     text NOT NULL,
  created_at  timestamptz NOT NULL
);
CREATE TABLE products (
  id          serial PRIMARY KEY,
  sku         text NOT NULL UNIQUE,
  title       text NOT NULL,
  price_cents integer NOT NULL
);
CREATE TABLE orders (
  id           serial PRIMARY KEY,
  customer_id  integer NOT NULL REFERENCES customers(id),
  status       text NOT NULL,
  total_cents  integer NOT NULL,
  placed_at    timestamptz NOT NULL
);
CREATE TABLE order_items (
  order_id    integer NOT NULL REFERENCES orders(id),
  product_id  integer NOT NULL REFERENCES products(id),
  quantity    integer NOT NULL,
  PRIMARY KEY (order_id, product_id)
);
CREATE INDEX orders_customer ON orders (customer_id);

INSERT INTO customers (name, email, country, created_at)
SELECT 'Customer ' || g,
       'customer' || g || '@northwind.example',
       (ARRAY['DE','FR','IN','US','BR','JP','NG','SE'])[1 + g % 8],
       timestamptz '2025-01-01' + (g * interval '9 hours')
FROM generate_series(1, 240) AS g;

INSERT INTO products (sku, title, price_cents)
SELECT 'NW-' || lpad(g::text, 4, '0'),
       (ARRAY['Backpack','Notebook','Lamp','Kettle','Headphones','Desk mat','Mug','Charger'])[1 + g % 8] || ' ' || g,
       500 + (g * 137) % 9500
FROM generate_series(1, 48) AS g;

INSERT INTO orders (customer_id, status, total_cents, placed_at)
SELECT 1 + (g * 7) % 240,
       (ARRAY['paid','paid','paid','shipped','refunded'])[1 + g % 5],
       1000 + (g * 313) % 40000,
       timestamptz '2025-03-01' + (g * interval '47 minutes')
FROM generate_series(1, 1800) AS g;

INSERT INTO order_items (order_id, product_id, quantity)
SELECT o.id, 1 + (o.id * 5 + k) % 48, 1 + (o.id + k) % 4
FROM orders o, generate_series(0, 2) AS k;
