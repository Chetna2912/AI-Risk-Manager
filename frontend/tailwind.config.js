/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        base: {
          950: "#05070d",
          900: "#0a0e17",
          850: "#0e1420",
          800: "#131a29",
          700: "#1c2536",
          600: "#2a3548",
          500: "#4a5872",
        },
        risk: {
          low: "#2dd4bf",
          medium: "#fbbf24",
          high: "#fb923c",
          critical: "#f87171",
        },
        accent: {
          DEFAULT: "#5b8def",
          bright: "#7ba6ff",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
