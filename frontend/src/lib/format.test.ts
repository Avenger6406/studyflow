import { clock, daysLeft, firstName, minutes, paceWords, parseDay, ranges } from './format';

describe('format', () => {
  it('formats minutes for humans', () => {
    expect(minutes(0)).toBe('0 min');
    expect(minutes(45.4)).toBe('45 min');
    expect(minutes(60)).toBe('1 h');
    expect(minutes(95)).toBe('1 h 35 min');
  });

  it('describes deadlines relative to today', () => {
    expect(daysLeft(0)).toBe('today');
    expect(daysLeft(1)).toBe('tomorrow');
    expect(daysLeft(5)).toBe('in 5 days');
    expect(daysLeft(21)).toBe('in 3 weeks');
    expect(daysLeft(-3)).toBe('3 days overdue');
  });

  it('parses ISO days without time zone drift', () => {
    expect(parseDay('2026-12-06').getUTCDate()).toBe(6);
  });

  it('words a pace factor', () => {
    expect(paceWords(1.32)).toBe('1.3× the planned time');
    expect(paceWords(0.8)).toBe('20% faster than planned');
    expect(paceWords(1.02)).toBe('about as planned');
  });

  it('uses the given name, which comes last in Vietnamese names', () => {
    expect(firstName('Cao Sơn Tùng Dương')).toBe('Dương');
    expect(firstName('Demo Student')).toBe('Demo');
  });

  it('formats a running timer', () => {
    expect(clock(65)).toBe('01:05');
    expect(clock(3725)).toBe('1:02:05');
  });
});

describe('ranges', () => {
  it('joins runs of consecutive numbers', () => {
    expect(ranges([1, 2, 3, 5, 7, 8])).toBe('1–3, 5, 7–8');
    expect(ranges([4])).toBe('4');
    expect(ranges([])).toBe('');
  });
});
