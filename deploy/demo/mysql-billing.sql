-- Northwind Labs billing database for the demo (MySQL). Deterministic.
CREATE TABLE customers (
  id INT PRIMARY KEY AUTO_INCREMENT,
  name VARCHAR(120) NOT NULL,
  plan VARCHAR(20) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE invoices (
  id INT PRIMARY KEY AUTO_INCREMENT,
  customer_id INT NOT NULL,
  amount_cents INT NOT NULL,
  status VARCHAR(20) NOT NULL,
  issued_at DATETIME NOT NULL,
  FOREIGN KEY (customer_id) REFERENCES customers(id)
) ENGINE=InnoDB;
CREATE TABLE payments (
  id INT PRIMARY KEY AUTO_INCREMENT,
  invoice_id INT NOT NULL,
  paid_cents INT NOT NULL,
  paid_at DATETIME NOT NULL,
  FOREIGN KEY (invoice_id) REFERENCES invoices(id)
) ENGINE=InnoDB;

INSERT INTO customers (name, plan)
WITH RECURSIVE n(g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM n WHERE g < 120)
SELECT CONCAT('Account ', g), ELT(1 + g % 3, 'starter', 'team', 'enterprise') FROM n;

INSERT INTO invoices (customer_id, amount_cents, status, issued_at)
WITH RECURSIVE n(g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM n WHERE g < 900)
SELECT 1 + (g * 11) % 120, 2900 + (g * 97) % 90000, ELT(1 + g % 4, 'paid', 'paid', 'open', 'void'),
       TIMESTAMP('2025-02-01 08:00:00') + INTERVAL g HOUR FROM n;

INSERT INTO payments (invoice_id, paid_cents, paid_at)
SELECT id, amount_cents, issued_at + INTERVAL 3 DAY FROM invoices WHERE status = 'paid';
