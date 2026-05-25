import React from 'react';
import { AlertCircle } from 'lucide-react';

interface ErrorBannerProps {
  message: string;
}

export const ErrorBanner: React.FC<ErrorBannerProps> = ({ message }) => {
  return (
    <div className="bg-rose-50 border border-rose-200 rounded-2xl p-5 flex items-start space-x-3.5 text-rose-700">
      <AlertCircle className="w-5 h-5 flex-shrink-0 text-rose-500 mt-0.5" />
      <div className="text-xs leading-relaxed">
        <h4 className="font-bold text-rose-800">Stance Engine Interrupted</h4>
        <p className="mt-1 text-rose-600">{message}</p>
        <p className="text-[10px] mt-2 font-mono text-rose-500/80">
          Ensure process.env.GEMINI_API_KEY is configured correctly in your project developer Secrets settings menu.
        </p>
      </div>
    </div>
  );
};
