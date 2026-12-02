/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#090e18',
        panel: '#101827',
        line: '#202c3d',
        mint: '#55e6bd',
        sky: '#63a8ff',
      },
    },
  },
  plugins: [],
}
