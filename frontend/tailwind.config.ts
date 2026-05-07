import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      // Responsive design targets per requirements 11.7: 1280 / 768 / 375.
      screens: {
        'sm-mobile': '375px',
        tablet: '768px',
        desktop: '1280px',
      },
      colors: {
        brand: {
          DEFAULT: '#0f766e',
          dark: '#0b524d',
        },
      },
    },
  },
  plugins: [],
} satisfies Config;
