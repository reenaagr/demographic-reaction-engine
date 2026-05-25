import React from 'react';

export const LoadingState: React.FC = () => {
  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-12 text-center shadow-sm space-y-4">
      <div className="flex items-center justify-center">
        <div className="relative flex items-center justify-center w-16 h-16">
          <span className="absolute inline-flex h-full w-full rounded-full bg-slate-200 animate-ping opacity-75"></span>
          <div className="w-10 h-10 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin text-indigo-500"></div>
        </div>
      </div>
      <div className="max-w-md mx-auto space-y-2">
        <h3 className="font-bold text-slate-900 text-sm uppercase tracking-wider">Synthesizing Demographic Profiles...</h3>
        <p className="text-xs text-slate-600 leading-relaxed">
          Gemini is evaluating your copy across political spectra, income levels, state regions, and occupations to output a segmented matrix analysis.
        </p>
      </div>
    </div>
  );
};
