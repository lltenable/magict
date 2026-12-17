namespace 魔力脚本
{
    internal static class Program
    {
        /// <summary>
        ///  The main entry point for the application.
        /// </summary>
        [STAThread]
        static void Main(string[] args)
        {
            // To customize application configuration such as set high DPI settings or default font,
            // see https://aka.ms/applicationconfiguration.
            ApplicationConfiguration.Initialize();
            if (args.Contains("--bounty", StringComparer.OrdinalIgnoreCase))
            {
                Application.Run(new BountyForm());
                return;
            }
            Application.Run(new Form1());
        }
    }
}
