// Run via `npm run gen:api` (the generator runs in an isolated npx env with TypeScript 5).
export default {
  input: './openapi.json',
  output: { path: 'src/api/gen', format: 'prettier', lint: null },
  plugins: [
    { name: '@hey-api/client-fetch', throwOnError: true },
    '@hey-api/typescript',
    '@hey-api/sdk',
  ],
}
