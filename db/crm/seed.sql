-- Вымышленные клиенты.
INSERT INTO crm.accounts VALUES
  ('acc-romashka', 'Ромашка-Логистика', 'team',      8, '2027-01-31'),
  ('acc-vektor',   'Вектор-Монтаж',     'business', 12, '2027-02-15'),
  ('acc-lipa',     'Липа и партнёры',   'start',     3, '2027-01-20');
INSERT INTO crm.contacts VALUES
  ('contact-romashka', 'acc-romashka', 'Анна',  true),
  ('contact-romashka-assistant', 'acc-romashka', 'Олег', false),
  ('contact-vektor',   'acc-vektor',   'Игорь', true),
  ('contact-lipa',     'acc-lipa',     'Вера',  true);
