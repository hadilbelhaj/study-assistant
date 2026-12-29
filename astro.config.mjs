// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  site: 'https://rag-study-assistant-docs.vercel.app',
  output: 'static',
  vite: {
    envDir: false,
    // The docs share a root with large Python environments and private course files.
    server: {
      watch: {
        ignored: ['**/.venv*/**', '**/data/**', '**/evaluation/**', '**/src/rag_study_assistant/**'],
      },
    },
  },
  integrations: [
    starlight({
      title: 'RAG Study Assistant',
      customCss: ['./src/styles/docs.css'],
      social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/hadilbelhaj/study-assistant' }],
      sidebar: [
        { label: 'Overview', link: '/' },
        { label: 'Tutorial', items: ['tutorials/first-question'] },
        { label: 'How-to guides', items: [
          'how-to/add-course', 'how-to/change-embedding-model', 'how-to/tune-chunking',
          'how-to/run-evaluations', 'how-to/verify-deepeval', 'how-to/check-regressions',
          'how-to/deploy-docker', 'how-to/release-api',
        ] },
        { label: 'Reference', items: [
          'reference/deepeval', 'reference/evaluation', 'reference/config', 'reference/api-cli',
          'reference/schemas', 'reference/container-image', 'reference/layout',
        ] },
        { label: 'Explanation', items: [
          'explanation/architecture', 'explanation/retrieval', 'explanation/deepeval',
          'explanation/trade-offs',
        ] },
        { label: 'Decisions', items: [{ autogenerate: { directory: 'decisions' } }] },
        { label: 'Writing and verification', items: ['reference/style', 'reference/documentation-audit'] },
      ],
    }),
  ],
});
