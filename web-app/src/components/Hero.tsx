import React from 'react';

export const Hero: React.FC = () => {
  return (
    <div className="bg-white border border-slate-200 text-slate-900 rounded-2xl p-6 sm:p-8 shadow-sm">
      <div className="max-w-2xl space-y-3">
        <h2 className="text-2xl sm:text-3xl font-light tracking-tight text-slate-900">
          Demographic Reaction Engine
        </h2>
        <p className="text-xs sm:text-sm text-slate-600 leading-relaxed font-normal">
          Test your startup pitches, product copies, advertising headlines, or national policy proposals across the diverse demographic distributions of the USA population. Powered by a seed-based replica of the <strong>NVIDIA Nemotron-Personas-USA</strong> framework.
        </p>
      </div>
    </div>
  );
};
