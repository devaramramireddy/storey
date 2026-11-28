export default function App() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 bg-slate-50 p-4 text-slate-900">
      <h1 className="text-4xl font-semibold tracking-tight">Storey</h1>
      <p className="text-slate-600">Your data, beautifully told. Just ask.</p>
      <button
        type="button"
        className="rounded-lg bg-slate-900 px-5 py-2.5 font-medium text-white hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
      >
        Sign in
      </button>
    </main>
  );
}
