// Сумма приходит из PostgreSQL строкой; форматируем строку, не превращая деньги в число с плавающей точкой.
const rub = (s) => {
  const [whole, cents = ''] = String(s).split('.');
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')},${cents.padEnd(2, '0').slice(0, 2)} ₽`;
};
const seatsWord = (n) => {
  const d = n % 10, h = n % 100;
  return d === 1 && h !== 11 ? 'место' : d >= 2 && d <= 4 && (h < 12 || h > 14) ? 'места' : 'мест';
};
