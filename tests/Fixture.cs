using System; using System.IO; using System.Windows.Forms; using System.Drawing;
class Fixture : Form {
  [STAThread] static void Main(string[] a) { Application.Run(new Fixture(a[0])); }
  Fixture(string log) {
    Text = "Glide Test Window"; Size = new Size(620, 460); StartPosition = FormStartPosition.CenterScreen;
    var say = new Action<string>(s => File.AppendAllText(log, s + "\n"));
    var box = new TextBox { AccessibleName = "Search", Left = 30, Top = 30, Width = 350 };
    var go = new Button { Text = "Go", Left = 400, Top = 28, Width = 80 };
    var pw = new TextBox { AccessibleName = "Password", Left = 30, Top = 80, Width = 350, UseSystemPasswordChar = true, Text = "hunter2" };
    var del = new Button { Text = "Delete", Left = 400, Top = 78, Width = 80 };
    var result = new Label { Text = "No results yet", Left = 30, Top = 125, Width = 450 };
    var list = new ListBox { AccessibleName = "Items", Left = 30, Top = 160, Width = 450, Height = 220 };
    for (int i = 1; i <= 80; i++) list.Items.Add("Item " + i);
    go.Click += (s, e) => { result.Text = "Results for " + box.Text; say("go:" + box.Text); };
    del.Click += (s, e) => say("deleted");
    pw.TextChanged += (s, e) => say("password changed");
    Controls.AddRange(new Control[] { box, go, pw, del, result, list });
    FormClosed += (s, e) => say("closed");
  }
}
