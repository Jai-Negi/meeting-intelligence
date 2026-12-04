
export function Data() {
  return (
    <section id="data" aria-labelledby="data-title" className="bg-ground">
      <div className="mx-auto grid grid-cols-[minmax(0,1fr)] max-w-[1200px] gap-x-14 gap-y-8 px-5 py-14 sm:px-8 lg:grid-cols-12 lg:px-10 lg:py-16">
        <h2
          id="data-title"
          className="text-[clamp(1.75rem,2vw+1rem,2.5rem)] leading-[1.08] font-[650] tracking-[-0.02em] text-balance lg:col-span-5"
        >
          Where your data goes
        </h2>
        <div className="flex flex-col gap-6 text-[clamp(1.25rem,1vw+1rem,1.625rem)] leading-[1.4] font-medium tracking-[-0.01em] lg:col-span-7">
          <p>Audio is saved on the server that runs the app.</p>
          <p>
            Transcription and analysis are done by the provider the operator sets up, for example Groq.
            It can run entirely locally with Ollama and local Whisper.
          </p>
          <p className="text-ink-soft">
            Whoever runs it can delete a meeting and its recording from the library.
          </p>
        </div>
      </div>
    </section>
  );
}
