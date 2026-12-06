import { courseColor } from './colors';

describe('courseColor', () => {
  it('maps palette colours to theme variables, case-insensitively', () => {
    expect(courseColor('#02948C')).toBe('var(--course-1)');
    expect(courseColor('#8c3f91')).toBe('var(--course-8)');
  });

  it('keeps colours outside the palette', () => {
    expect(courseColor('#123456')).toBe('#123456');
  });
});
