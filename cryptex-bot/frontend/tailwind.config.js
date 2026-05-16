/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#070a0f',
        surface: '#0d1117',
        surface2: '#131a24',
        border: '#1e2d3d',
        accent: '#00e5ff',
        green: '#00ff88',
        red: '#ff3d71',
        yellow: '#ffd60a',
        text: '#e2e8f0',
      },
      fontFamily: {
        mono: ['"Space Mono"', 'monospace'],
        sans: ['Syne', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
